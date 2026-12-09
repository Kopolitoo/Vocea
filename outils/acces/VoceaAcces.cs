// VoceaAcces : assistant d'accessibilité de Vocea (statut UIAccess).
// Seul rôle : cliquer le bouton dont on donne le nom dans une fenêtre que Vocea ne peut pas
// atteindre : Windows Hello, la question du contrôle de compte, ou un programme lancé en
// administrateur (installateur…). Vocea, lui, n'a aucun droit particulier ; il appelle cet assistant.
//
// Précautions :
//  - n'agit QUE si la fenêtre au premier plan est Windows Hello (credentialuibroker.exe), la
//    question du contrôle de compte (consent.exe) ou celle d'un programme administrateur ;
//    jamais l'écran de connexion (logonui.exe) ;
//  - n'obéit qu'à Vocea : le programme qui le lance doit se trouver dans le dossier inscrit
//    dans « autorise.txt » (à côté de l'assistant, dans Program Files : modifiable seulement
//    par un administrateur) ;
//  - ne lit ni ne tape aucun texte ; journal : %LOCALAPPDATA%\Vocea\acces.log (noms de boutons).
//
// Usage : VoceaAcces.exe clic "<nom du bouton>"
//         VoceaAcces.exe souris <clic|clic_droit|double_clic>   (à la position du curseur : quand un
//         programme administrateur est au premier plan, Windows bloque les clics de Vocea, même
//         ailleurs à l'écran ; « pam » passe alors par ici)
// Code de sortie : 0 cliqué, 2 bouton introuvable, 3 fenêtre non autorisée,
//                  4 demande refusée (ne vient pas de Vocea), 5 erreur, 6 mauvais usage.
// Compilé par compiler.ps1 (compilateur C# de Windows, C# 5 : pas de syntaxe récente).
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Automation;

static class VoceaAcces
{
    // Windows Hello, et la question du contrôle de compte (UAC) quand elle s'affiche sur le bureau
    // normal (réglage « ne pas estomper mon Bureau ») ; sur le bureau sécurisé, rien n'y accède.
    static readonly string[] Allowed = { "credentialuibroker.exe", "consent.exe" };
    const string SecurityDialogClass = "Credential Dialog Xaml Host";
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern int GetClassName(IntPtr h, StringBuilder buf, int max);

    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
    [DllImport("user32.dll")] static extern bool GetCursorPos(out POINT p);
    [DllImport("user32.dll")] static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll")] static extern void mouse_event(uint f, int x, int y, uint d, UIntPtr e);
    [DllImport("user32.dll")] static extern void keybd_event(byte vk, byte scan, uint f, UIntPtr e);
    [DllImport("kernel32.dll")] static extern IntPtr OpenProcess(uint access, bool inherit, uint pid);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
    static extern bool QueryFullProcessImageName(IntPtr h, int flags, StringBuilder buf, ref int size);
    [DllImport("advapi32.dll")] static extern bool OpenProcessToken(IntPtr h, uint access, out IntPtr token);
    [DllImport("advapi32.dll")]
    static extern bool GetTokenInformation(IntPtr token, int cls, out int info, int len, out int ret);
    [DllImport("ntdll.dll")]
    static extern int NtQueryInformationProcess(IntPtr h, int cls, ref PBI info, int len, out int ret);

    [StructLayout(LayoutKind.Sequential)] struct POINT { public int X, Y; }
    [StructLayout(LayoutKind.Sequential)]
    struct PBI { public IntPtr R1, Peb, R2a, R2b, UniqueId, Parent; }

    static string Log = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                     "Vocea", "acces.log");

    static void Write(string msg)
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(Log));
            File.AppendAllText(Log, DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + "  " + msg + Environment.NewLine,
                               Encoding.UTF8);
        }
        catch { }
    }

    static string ImagePath(uint pid)
    {
        IntPtr h = OpenProcess(0x1000, false, pid);          // PROCESS_QUERY_LIMITED_INFORMATION
        if (h == IntPtr.Zero) return "";
        try
        {
            var sb = new StringBuilder(1024); int n = sb.Capacity;
            return QueryFullProcessImageName(h, 0, sb, ref n) ? sb.ToString() : "";
        }
        finally { CloseHandle(h); }
    }

    // Programme lancé en administrateur (jeton élevé) : Vocea ne peut ni le lire ni y cliquer.
    static bool IsElevated(uint pid)
    {
        IntPtr h = OpenProcess(0x1000, false, pid);          // PROCESS_QUERY_LIMITED_INFORMATION
        if (h == IntPtr.Zero) return false;
        try
        {
            IntPtr token;
            if (!OpenProcessToken(h, 0x0008, out token)) return false;   // TOKEN_QUERY
            try { int elevated, ret; return GetTokenInformation(token, 20, out elevated, 4, out ret) && elevated != 0; }
            finally { CloseHandle(token); }                  // 20 = TokenElevation
        }
        finally { CloseHandle(h); }
    }

    static string ParentPath()
    {
        var info = new PBI(); int ret;
        IntPtr self = System.Diagnostics.Process.GetCurrentProcess().Handle;
        if (NtQueryInformationProcess(self, 0, ref info, Marshal.SizeOf(info), out ret) != 0) return "";
        return ImagePath((uint)info.Parent.ToInt64());
    }

    static string Norm(string s)
    {
        s = (s ?? "").Replace("&", "").ToLowerInvariant().Normalize(NormalizationForm.FormD);
        var sb = new StringBuilder();
        foreach (char c in s)
            if (CharUnicodeInfo.GetUnicodeCategory(c) != UnicodeCategory.NonSpacingMark)
                sb.Append(char.IsLetterOrDigit(c) ? c : ' ');
        return string.Join(" ", sb.ToString().Split(new[] { ' ' }, StringSplitOptions.RemoveEmptyEntries));
    }

    static bool CallerIsVocea(out string parent)
    {
        parent = ParentPath();
        string file = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "autorise.txt");
        if (!File.Exists(file) || parent == "") return false;
        foreach (string line in File.ReadAllLines(file))
        {
            string p = line.Trim();
            if (p.Length > 3 && parent.StartsWith(p, StringComparison.OrdinalIgnoreCase)) return true;
        }
        return false;
    }

    static void Key(byte vk)
    {
        keybd_event(vk, 0, 0, UIntPtr.Zero);
        keybd_event(vk, 0, 2, UIntPtr.Zero);                 // KEYEVENTF_KEYUP
    }

    static int Main(string[] args)
    {
        try
        {
            if (args.Length != 2 || (args[0] != "clic" && args[0] != "souris")) { Write("usage incorrect"); return 6; }
            string parent;
            if (!CallerIsVocea(out parent)) { Write("refusé : demande venant de « " + parent + " »"); return 4; }

            IntPtr hwnd = GetForegroundWindow(); uint pid;
            GetWindowThreadProcessId(hwnd, out pid);
            string exe = Path.GetFileName(ImagePath(pid)).ToLowerInvariant();
            var cls = new StringBuilder(256); GetClassName(hwnd, cls, cls.Capacity);
            // consent.exe tourne en SYSTEM : son chemin peut être illisible ; sa fenêtre a la même classe
            // que Windows Hello (« Credential Dialog Xaml Host »)
            bool security = Array.IndexOf(Allowed, exe) >= 0 || (exe == "" && cls.ToString() == SecurityDialogClass);
            bool admin = !security && exe != "logonui.exe" && exe != "" && IsElevated(pid);
            if (!security && !admin) { Write("refusé : fenêtre de « " + exe + " » (" + cls + ")"); return 3; }

            if (args[0] == "souris")
            {
                // le clic tombe où est le curseur (Prunel ou la souris l'y a mis)
                uint down = 0x02, up = 0x04; int n = 1;                 // gauche
                if (args[1] == "clic_droit") { down = 0x08; up = 0x10; }
                else if (args[1] == "double_clic") n = 2;
                else if (args[1] != "clic") { Write("souris : action inconnue " + args[1]); return 6; }
                for (int i = 0; i < n; i++)
                {
                    mouse_event(down, 0, 0, 0, UIntPtr.Zero); mouse_event(up, 0, 0, 0, UIntPtr.Zero);
                    if (i + 1 < n) System.Threading.Thread.Sleep(60);
                }
                Write("souris : " + args[1] + " (premier plan : « " + exe + " »" + (admin ? ", administrateur" : "") + ")");
                return 0;
            }

            string want = Norm(args[1]);
            AutomationElement root = AutomationElement.FromHandle(hwnd);
            var buttons = root.FindAll(TreeScope.Descendants,
                new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Button));
            var names = new List<string>();
            AutomationElement best = null; int bestScore = 0;
            foreach (AutomationElement b in buttons)
            {
                string name = b.Current.Name; names.Add(name);
                if (!b.Current.IsEnabled || b.Current.IsOffscreen) continue;
                string n = Norm(name);
                int score = n == want ? 3 : n.StartsWith(want) ? 2 : (" " + n + " ").Contains(" " + want + " ") ? 1 : 0;
                if (score > bestScore) { best = b; bestScore = score; }
            }
            if (best == null && admin)
            {
                Write("« " + args[1] + " » introuvable dans « " + exe + " » (administrateur) ; boutons : "
                      + string.Join(", ", names.ToArray()));
                return 2;
            }
            if (best == null)
            {
                // fenêtre illisible : Entrée valide le bouton principal, Échap annule.
                // Contrôle de compte : le focus est sur « Non » (par prudence) ; Maj+Tab le passe
                // sur « Oui ». Si la mise en page changeait, on tomberait ailleurs, jamais sur un
                // « Oui » non voulu.
                bool consent = exe == "consent.exe" || exe == "";
                if (buttons.Count == 0 && consent && (want == "oui" || want == "ok" || want == "continuer"))
                {
                    keybd_event(0x10, 0, 0, UIntPtr.Zero); Key(0x09); keybd_event(0x10, 0, 2, UIntPtr.Zero);
                    System.Threading.Thread.Sleep(80);
                    Key(0x0D);
                    Write("« " + args[1] + " » : contrôle de compte, Maj+Tab puis Entrée");
                    return 0;
                }
                if (buttons.Count == 0 && (want == "ok" || want == "valider" || want == "oui" || want == "continuer"))
                { Key(0x0D); Write("« " + args[1] + " » : fenêtre illisible, touche Entrée"); return 0; }
                if (buttons.Count == 0 && (want == "annuler" || want == "non" || want == "fermer"))
                { Key(0x1B); Write("« " + args[1] + " » : fenêtre illisible, touche Échap"); return 0; }
                Write("« " + args[1] + " » introuvable ; boutons : " + string.Join(", ", names.ToArray()));
                return 2;
            }

            object pattern;
            if (best.TryGetCurrentPattern(InvokePattern.Pattern, out pattern))
                ((InvokePattern)pattern).Invoke();
            else
            {
                var r = best.Current.BoundingRectangle; POINT old; GetCursorPos(out old);
                SetCursorPos((int)(r.Left + r.Width / 2), (int)(r.Top + r.Height / 2));
                mouse_event(0x02, 0, 0, 0, UIntPtr.Zero); mouse_event(0x04, 0, 0, 0, UIntPtr.Zero);
                SetCursorPos(old.X, old.Y);
            }
            Write("cliqué « " + best.Current.Name + " » (demandé : « " + args[1] + " »)"
                  + (admin ? " dans « " + exe + " » (administrateur)" : ""));
            return 0;
        }
        catch (Exception ex) { Write("erreur : " + ex.GetType().Name + " " + ex.Message); return 5; }
    }
}
