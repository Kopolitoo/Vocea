// Lanceur Vocea.exe : démarre Vocea (.venv\Scripts\pythonw.exe -m vocea) depuis son dossier.
// Il ne sert qu'à ce que Windows affiche « Vocea » (et son icône) au lieu de « pythonw » :
// menu Démarrer, applications au démarrage, bureau. Compilé par compiler.ps1 (fabriquer.ps1
// de l'installateur), avec le compilateur C# fourni avec Windows (.NET Framework 4).
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("Vocea")]
[assembly: AssemblyProduct("Vocea")]
[assembly: AssemblyDescription("Dictée et commandes vocales")]

static class Lanceur
{
    [STAThread]
    static int Main(string[] args)
    {
        string dossier = AppDomain.CurrentDomain.BaseDirectory;
        string python = Path.Combine(dossier, @".venv\Scripts\pythonw.exe");
        if (!File.Exists(python))
        {
            MessageBox.Show(
                "Python est introuvable dans le dossier de Vocea :\n" + python +
                "\n\nPour réparer : menu Démarrer > Vocea - outils > Réparer l'installation de Vocea.",
                "Vocea", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        // Les paramètres reçus (par exemple --console) sont passés à Vocea.
        string suite = "";
        foreach (string a in args)
            suite += " \"" + a.Replace("\"", "\\\"") + "\"";
        var demarrage = new ProcessStartInfo(python, "-m vocea" + suite)
        {
            WorkingDirectory = dossier,
            UseShellExecute = false,
        };
        Process.Start(demarrage);
        return 0;
    }
}
