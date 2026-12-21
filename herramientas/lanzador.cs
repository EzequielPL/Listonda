// Listonda.exe de la versión portable: abre la app con el Python que va en la carpeta «app».
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("Listonda")]
[assembly: AssemblyProduct("Listonda")]
[assembly: AssemblyVersion("@VERSION@.0")]

static class Lanzador
{
    [STAThread]
    static int Main()
    {
        string app = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "app");
        string python = Path.Combine(app, "python", "pythonw.exe");
        if (!File.Exists(python))
            return Error("Falta la carpeta «app».\n\nDescomprime el ZIP completo y abre Listonda.exe desde la carpeta "
                         + "descomprimida, sin sacarlo de ella.");
        try
        {
            Process.Start(new ProcessStartInfo(python, "-m listonda.gui") { WorkingDirectory = app, UseShellExecute = false });
            return 0;
        }
        catch (Exception e)
        {
            return Error("No se pudo abrir Listonda.\n\n" + e.Message);
        }
    }

    static int Error(string texto)
    {
        MessageBox.Show(texto, "Listonda", MessageBoxButtons.OK, MessageBoxIcon.Error);
        return 1;
    }
}
