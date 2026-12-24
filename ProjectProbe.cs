using System.ComponentModel;
using System.Diagnostics;
using System.Text;
using System.Text.Json;
using Microsoft.Win32;
using ModelContextProtocol.Server;
static partial class Classic
{
    [McpServerTool(Name="wincc_installation_check",ReadOnly=true),Description("Версии служб WinCC и SQL, роль установки, наличие SQL-скриптов и диагностика 0x80046101. Без доступа к лицензиям и проектам.")]
    public static string InstallationCheck(){
        using var x86=RegistryKey.OpenBaseKey(RegistryHive.LocalMachine,RegistryView.Registry32);
        using var x64=RegistryKey.OpenBaseKey(RegistryHive.LocalMachine,RegistryView.Registry64);
        using var setup=x86.OpenSubKey(@"SOFTWARE\Siemens\WinCC\Setup");
        using var sql=x64.OpenSubKey(@"SOFTWARE\Microsoft\Microsoft SQL Server\Instance Names\SQL");
        var instance=sql?.GetValue("WINCC") as string;
        var common=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonProgramFilesX86),"Siemens");
        var archive=Path.Combine(common,"CommonArchiving");
        var paths=new[]{Path.Combine(Bin,"CCProjectMgr.exe"),Path.Combine(Bin,"Grafexe.exe"),
            Path.Combine(archive,"CCDBUtils.exe"),Path.Combine(common,"bin","CCLicenseService.exe"),
            Path.Combine(common,"bin","CCLicenseDll.dll"),Path.Combine(Bin,"RtpuInterop.dll"),
            Path.Combine(common,"bin","RtpuInterop.dll"),Path.Combine(common,"bin","CSRT.dll"),
            Path.Combine(Bin,"dmclient.dll"),Path.Combine(Bin,"PDLCSAPI.dll")};
        var versions=paths.Select(file=>new{file,version=File.Exists(file)?FileVersionInfo.GetVersionInfo(file).FileVersion:null});
        var missing=new[]{"Assembly_Setup","Sec_Alltogether","CCInit_Master","CCInit_CS","CCInit_RT"}
            .Where(n=>!File.Exists(Path.Combine(archive,n+".sql"))).ToArray();
        var services=new[]{"CCProjectMgr","CCDBUtils","CCLicenseService","almservice","MSSQL$WINCC"}.Select(name=>{
            using var sc=x64.OpenSubKey(@"SYSTEM\CurrentControlSet\Services\"+name);
            return new{name,installed=sc!=null,start=sc?.GetValue("Start")};
        });
        return Json(new{version=setup?.GetValue("Version"),role=setup?.GetValue("ProdType"),instance,
            missing,sqlScriptNote="Поле missing перечисляет временные скрипты. Установщик WinCC 8.0 удаляет их на этапе DeleteFilesAtEnd. Проверяйте результаты инициализации в журналах SQL и WinCC.",
            versions,services,code="0x80046101",symbol="CCF_STORAGE_PM_E_NO_PROJECT_OPEN",meaning="Общий отказ открытия. Код не указывает причину."});
    }
    [McpServerTool(Name="wincc_lab_station",ReadOnly=true),Description("Проверить имя станции и блокировку копии через 32-битный Siemens CCDmPrjOperations. Не переименовывает станцию.")]
    public static async Task<string> LabStation(string project){
        LabProject(project);
        var exe=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows),@"SysWOW64\WindowsPowerShell\v1.0\powershell.exe");
        const string script="""
        $ErrorActionPreference='Stop'
        [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
        $p=$env:WINCC_MCP_LAB_FILE
        $dm=New-Object -ComObject CCDmPrjOperations.CCDmPrjOperations
        $server=$dm.GetServer($p)
        $locked=$dm.WinCCProjectIsLocked($p)
        @{station=$server;local=$env:COMPUTERNAME;matches=($server -eq $env:COMPUTERNAME);lockCode=$locked}|ConvertTo-Json -Compress
        """;
        var start=new ProcessStartInfo(exe){
            WorkingDirectory=Bin,CreateNoWindow=true,UseShellExecute=false,RedirectStandardOutput=true,
            RedirectStandardError=true,StandardOutputEncoding=Encoding.UTF8,ArgumentList={"-NoProfile","-NonInteractive","-Command",script}
        };
        start.Environment["WINCC_MCP_LAB_FILE"]=Path.GetFullPath(project);
        using var p=Process.Start(start)!;
        using var limit=new CancellationTokenSource(TimeSpan.FromSeconds(30));
        try{
            var output=p.StandardOutput.ReadToEndAsync();
            var error=p.StandardError.ReadToEndAsync();
            await p.WaitForExitAsync(limit.Token);
            if(p.ExitCode!=0)return Json(new{ok=false,stage="CCDmPrjOperations",error=await error});
            return JsonSerializer.Deserialize<JsonElement>(await output).GetRawText();
        }finally{if(!p.HasExited)p.Kill(true);}
    }
}
