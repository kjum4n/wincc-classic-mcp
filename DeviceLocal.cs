using System.ComponentModel;
using Microsoft.Win32;
using ModelContextProtocol.Server;

static partial class Classic {
    [McpServerTool(Name="wincc_device_local",ReadOnly=true),Description("Локальные COM-порты и регистрации OPC DA 1/2/3 по категориям COM x86 и x64. Без запуска серверов и открытия портов.")]
    public static string DeviceLocal(){
        var servers=new List<object>();
        var ports=new List<object>();
        using(var serial=Registry.LocalMachine.OpenSubKey(@"HARDWARE\DEVICEMAP\SERIALCOMM"))
            if(serial!=null)foreach(var key in serial.GetValueNames())ports.Add(new{port=serial.GetValue(key),device=key});
        var cats=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase){
            ["{63D5F430-CFE4-11D1-B2C8-0060083BA1FB}"]="DA1",
            ["{63D5F432-CFE4-11D1-B2C8-0060083BA1FB}"]="DA2",
            ["{CC603642-66D7-48F1-B69A-B625E73652D7}"]="DA3"
        };
        int skipped=0;
        foreach(var view in new[]{RegistryView.Registry32,RegistryView.Registry64}){
            using var root=RegistryKey.OpenBaseKey(RegistryHive.ClassesRoot,view);
            using var cls=root.OpenSubKey("CLSID");
            if(cls==null)continue;
            foreach(var id in cls.GetSubKeyNames()){
                try{
                    using var categories=cls.OpenSubKey(id+@"\Implemented Categories");
                    if(categories==null)continue;
                    var versions=categories.GetSubKeyNames().Where(cats.ContainsKey).Select(x=>cats[x]).ToArray();
                    if(versions.Length==0)continue;
                    using var prog=cls.OpenSubKey(id+@"\ProgID");
                    using var local=cls.OpenSubKey(id+@"\LocalServer32");
                    using var dll=cls.OpenSubKey(id+@"\InprocServer32");
                    using var inactive=cls.OpenSubKey(id+@"\_LocalServer32");
                    var activation=local?.GetValue("")!=null?"registered":inactive?.GetValue("")!=null?"inactive":dll?.GetValue("")!=null?"inproc":"unknown";
                    servers.Add(new{activation,view=view.ToString(),id,progId=prog?.GetValue(""),versions,localServer=local?.GetValue("")!=null,inProcess=dll?.GetValue("")!=null});
                }catch(Exception ex)when(ex is UnauthorizedAccessException or IOException or System.Security.SecurityException){skipped++;}
            }
        }
        return Json(new{ports,servers,skipped});
    }
}
