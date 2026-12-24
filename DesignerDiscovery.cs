using Microsoft.Win32;
using System.Text.RegularExpressions;

static class DesignerDiscovery
{
    // Read registered type library metadata only. Never instantiate COM classes.
    public static IEnumerable<object> Libraries(RegistryKey classes)
    {
        using var libs=classes.OpenSubKey("TypeLib");
        if(libs==null) yield break;
        foreach(var guid in libs.GetSubKeyNames())
        {
            using var library=libs.OpenSubKey(guid);
            if(library==null) continue;
            foreach(var version in library.GetSubKeyNames())
            {
                using var entry=library.OpenSubKey(version);
                var title=entry?.GetValue("") as string;
                if(title==null || !Regex.IsMatch(title,"WinCC|HMIGO|GraCS|Graphics Designer|Siemens HMI",RegexOptions.IgnoreCase)) continue;
                yield return new {title,guid,version};
            }
        }
    }
}
