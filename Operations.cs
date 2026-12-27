using System.ComponentModel;
using System.Reflection.PortableExecutable;
using System.Text.Json;
using ModelContextProtocol.Server;

static partial class Classic
{
    internal static bool AuditOnly;
    // Explicit opt-in. New tools must never appear remotely by accident.
    internal static readonly HashSet<string> RemoteTools = [
        "wincc_environment","wincc_installation_check","wincc_session_info","wincc_channel_inventory",
        "wincc_access_plan","wincc_topology_audit","wincc_web_map","wincc_alarm_sequence",
        "wincc_tag_audit","wincc_sample_check"
    ];
    static readonly StringComparer Fold30 = StringComparer.OrdinalIgnoreCase;
    static string Str30(JsonElement obj,string key) =>
        obj.TryGetProperty(key,out var v) ? v.GetString()?.Trim() ?? "" : "";
    static string Required30(JsonElement obj,string key) =>
        Str30(obj,key) is {Length:>0} s ? s : throw new ArgumentException(key);
    static IEnumerable<JsonElement> Rows30(JsonElement data) {
        if(data.ValueKind!=JsonValueKind.Array || data.GetArrayLength()>50000)
            throw new ArgumentException("Expected array, maximum 50000 rows");
        return data.EnumerateArray();
    }
    static string[] List30(JsonElement row,string name) =>
        Rows30(row.GetProperty(name)).Select(x=>x.GetString() is {Length:>0} s?s:throw new ArgumentException(name)).ToArray();

    [McpServerTool(Name="wincc_session_info",ReadOnly=true),Description("Профиль MCP, номер сеанса Windows, доступность помощников. Не доказывает доступ к рабочему столу WinCC.")]
    public static string Session30() {
        string[] expected=["RuntimeRead.exe","wincc80.exe","wincc81.exe","logging80.exe","logging81.exe",
            "global80.exe","global81.exe","python-path.txt","pdl.py","tag_ops.py","graphics.py"];
        return Json(new {profile=AuditOnly?"ssh-audit":"full",session=System.Diagnostics.Process.GetCurrentProcess().SessionId,
            interactive=Environment.UserInteractive,missing=expected.Where(x=>!File.Exists(Path.Combine(AppContext.BaseDirectory,x))),
            restrictedTools=RemoteTools.Order()});
    }

    [McpServerTool(Name="wincc_channel_inventory",ReadOnly=true),Description("Установленные .chn в WinCC bin. SHA-256 и архитектура PE без загрузки библиотек. expected — объект имя.chn → SHA-256.")]
    public static string Channels30(JsonElement? expected=null) {
        var check=new Dictionary<string,string>(Fold30);
        if(expected is {} e) foreach(var item in e.EnumerateObject()) {
            var hash=item.Value.GetString()??"";
            if(!item.Name.EndsWith(".chn",StringComparison.OrdinalIgnoreCase)||Path.GetFileName(item.Name)!=item.Name||
                hash.Length!=64||!hash.All(Uri.IsHexDigit)) throw new ArgumentException("name.chn / SHA256");
            check.Add(item.Name,hash);
        }
        var found=new List<object>();
        foreach(var f in Directory.EnumerateFiles(Bin,"*.chn",SearchOption.TopDirectoryOnly)) {
            string name=Path.GetFileName(f);
            try {
                if(File.GetAttributes(f).HasFlag(FileAttributes.ReparsePoint)) throw new IOException("link");
                using var pe=new PEReader(File.OpenRead(f));
                var machine=pe.PEHeaders.CoffHeader.Machine.ToString();
                var sha256=FileDigest(f);
                found.Add(new{name,machine,sha256,status=check.Remove(name,out var want)?
                    (Fold30.Equals(want,sha256)?"match":"mismatch"):"unchecked"});
            } catch(Exception ex){found.Add(new{name,status="unreadable",reason=ex.GetType().Name});}
        }
        return Json(new{found,unverified=check.Keys});
    }

    [McpServerTool(Name="wincc_access_plan",ReadOnly=true),Description("Сравнить матрицы доступа без паролей. current и desired — массивы {name,group,rights:[int],timeoutMinutes:int,monitor:bool}. План без применения.")]
    public static string Access30(JsonElement current,JsonElement desired) {
        static Dictionary<string,string> Matrix(JsonElement a,List<string> issues) {
            var result=new Dictionary<string,string>(Fold30);
            foreach(var r in Rows30(a)) {
                if(r.EnumerateObject().Any(p=>p.Name is not ("name" or "group" or "rights" or "timeoutMinutes" or "monitor")))
                    throw new ArgumentException("Only access metadata accepted");
                var name=Required30(r,"name"); var group=Required30(r,"group");
                var rights=Rows30(r.GetProperty("rights")).Select(v=>v.GetInt32()).Distinct().Order().ToArray();
                int timeout=r.GetProperty("timeoutMinutes").GetInt32();
                bool monitor=r.GetProperty("monitor").GetBoolean();
                if(timeout<0||rights.Any(i=>i<=0))throw new ArgumentException("rights / timeout");
                if(monitor && !rights.SequenceEqual(new[]{1002})) issues.Add(name+": monitor policy");
                if(!monitor && rights.Contains(1002))issues.Add(name+": check 1002");
                result.Add(name,Json(new{group,rights,timeout,monitor}));
            }
            return result;
        }
        List<string> before=[],after=[];
        var a=Matrix(current,before);var b=Matrix(desired,after);
        return Json(new{applied=false,before,after,create=b.Keys.Except(a.Keys,Fold30),reviewRemoval=a.Keys.Except(b.Keys,Fold30),
            change=b.Keys.Where(k=>a.ContainsKey(k)&&a[k]!=b[k]).Select(k=>new{name=k,from=JsonSerializer.Deserialize<JsonElement>(a[k]),to=JsonSerializer.Deserialize<JsonElement>(b[k])})});
    }

    [McpServerTool(Name="wincc_topology_audit",ReadOnly=true),Description("Сверить сводку приёмки Multi-User с требованиями. Не проверяет наличие лицензии. Поля evidence описаны в OPERATIONS.md.")]
    public static string Topology30(JsonElement evidence,int nativeClients,int monitors,int configuredClients) {
        if(nativeClients<0||configuredClients<nativeClients||monitors<0)throw new ArgumentException("clients");
        var pending=new List<string>();
        foreach(var (key,minimum) in new[]{("nativeClientsConfigured",configuredClients),("remoteClientsTested",nativeClients),("browserSessionsTested",monitors)})
            if(!evidence.TryGetProperty(key,out var x)||x.GetInt32()<minimum)pending.Add(key);
        if(monitors>0 && (!evidence.TryGetProperty("permission",out var id)||id.GetInt32()!=1002))pending.Add("permission");
        foreach(string key in new[]{"temporaryUsersInDelivery","physicalWrites"})
            if(!evidence.TryGetProperty(key,out var x)||x.GetInt32()!=0)pending.Add(key);
        foreach(string key in new[]{"serviceModeTested","licensesVerified","monitorDenialsTested","independentSessionsTested"})
            if(!evidence.TryGetProperty(key,out var x)||x.ValueKind!=JsonValueKind.True)pending.Add(key);
        return Json(new{pending,source="supplied evidence only",reserve=configuredClients-nativeClients});
    }

    [McpServerTool(Name="wincc_web_map",ReadOnly=true),Description("Проверка WebMap по точке входа. Каждый экран задаёт links, values, trends и необязательный alarmFilter. Проверяет граф навигации и ссылки на каталоги.")]
    public static string Web30(JsonElement map,string entry,string[]? tags=null,string[]? archives=null) {
        var pages=map.EnumerateObject().ToDictionary(p=>p.Name,p=>p.Value,Fold30);
        if(!pages.ContainsKey(entry))throw new ArgumentException("entry");
        var reachable=new HashSet<string>(Fold30);var queue=new Queue<string>();queue.Enqueue(entry);
        while(queue.TryDequeue(out var s))if(pages.ContainsKey(s)&&reachable.Add(s))
            foreach(var link in List30(pages[s],"links"))queue.Enqueue(link);
        var links=pages.Values.SelectMany(r=>List30(r,"links")).ToArray();
        var values=pages.Values.SelectMany(r=>List30(r,"values")).ToArray();
        var trends=pages.Values.SelectMany(r=>List30(r,"trends")).ToArray();
        return Json(new{pages=pages.Count,values=values.Length,trends=trends.Length,links=links.Length,
            alarms=pages.Values.Count(r=>Str30(r,"alarmFilter")!=""),unreachable=pages.Keys.Except(reachable,Fold30),
            broken=links.Except(pages.Keys,Fold30),unknownTags=tags==null?null:values.Except(tags,Fold30),
            unknownArchives=archives==null?null:trends.Except(archives,Fold30),browserTested=false});
    }

    [McpServerTool(Name="wincc_web_pdl",ReadOnly=true),Description("Статический поиск известных записей PDL и отсутствующих целей навигации в проекте. Не подтверждает запрет команд или совместимость WebUX.")]
    public static async Task<string> WebPdl30(string project,string screen="") {
        var writes=JsonSerializer.Deserialize<JsonElement>(await PdlWrites(project,screen,limit:100));
        var nav=JsonSerializer.Deserialize<JsonElement>(await PdlNavigation(project,screen,limit:100));
        return Json(new{writes,navigationTotal=nav.GetProperty("total"),navigationErrors=nav.GetProperty("errors"),
            partial=nav.GetProperty("total").GetInt32()>100||writes.GetProperty("total").GetInt32()>100||
                nav.GetProperty("errorCount").GetInt32()>0||writes.GetProperty("errorCount").GetInt32()>0,
            missingInFirst100=Rows30(nav.GetProperty("items")).Where(x=>!x.GetProperty("basenameFound").GetBoolean())});
    }

    [McpServerTool(Name="wincc_tag_audit",ReadOnly=true),Description("Каталог Tag Management {tags,connections,total}. Ищет дубли, пустые группы, несвязанные адреса. scaleMin/scaleMax проверяются только при наличии.")]
    public static string Tags30(JsonElement catalog) {
        var tags=Rows30(catalog.GetProperty("tags")).ToArray();
        var links=Rows30(catalog.GetProperty("connections")).Select(r=>Required30(r,"connection")).ToArray();
        var known=links.ToHashSet(Fold30);
        var external=tags.Where(t=>Str30(t,"connection")!="").ToArray();
        var duplicates=external.Where(t=>Str30(t,"address")!="").GroupBy(t=>
            Json(new[]{Str30(t,"connection"),Str30(t,"address")}),Fold30).Where(g=>g.Count()>1)
            .Select(g=>g.Select(t=>Required30(t,"name")));
        var scales=tags.Where(t=>t.TryGetProperty("scaleMin",out _)||t.TryGetProperty("scaleMax",out _)).ToArray();
        return Json(new{rows=tags.Length,externalRows=external.Length,internalRows=tags.Length-external.Length,
            partial=!catalog.TryGetProperty("total",out var n)||n.GetInt32()!=tags.Length,
            duplicateNames=tags.GroupBy(t=>Required30(t,"name"),Fold30).Where(g=>g.Count()>1).Select(g=>g.Key),
            duplicateConnections=links.GroupBy(x=>x,Fold30).Where(g=>g.Count()>1).Select(g=>g.Key),
            reviewSharedAddresses=duplicates,ungrouped=tags.Where(t=>Str30(t,"group")=="").Select(t=>Required30(t,"name")),
            unresolved=external.Where(t=>!known.Contains(Str30(t,"connection"))||Str30(t,"address")=="").Select(t=>Required30(t,"name")),
            scalesChecked=scales.Length,reviewScale=scales.Where(t=>!t.TryGetProperty("scaleMin",out var lo)||
                !t.TryGetProperty("scaleMax",out var hi)||lo.GetDouble()>=hi.GetDouble()).Select(t=>Required30(t,"name"))});
    }

    [McpServerTool(Name="wincc_alarm_sequence",ReadOnly=true),Description("Сверка тестового ряда одного события {ms,active,good,event?,user?}. event = on/off/ack. Плохое качество сбрасывает отсчёт, без ложного снятия. Модель, без записи.")]
    public static string Alarm30(JsonElement rows,long delayMs,bool logReturn=true) {
        if(delayMs<0)throw new ArgumentException("delayMs");
        long prev=-1;long? start=null;
        bool active=false,acked=false;
        var issues=new List<object>();int on=0,off=0,ack=0,bad=0;
        foreach(var r in Rows30(rows)) {
            long ms=r.GetProperty("ms").GetInt64();if(ms<prev||ms<0)throw new ArgumentException("time order");prev=ms;
            string observed=Str30(r,"event"),expected="";
            bool good=r.GetProperty("good").GetBoolean();
            if(!good){bad++;start=null;}
            else if(!r.GetProperty("active").GetBoolean()) {
                if(active&&logReturn){expected="off";off++;}
                active=false;start=null;
            } else if(!active) {
                start??=ms;
                if(ms-start.Value>=delayMs){active=true;acked=false;expected="on";on++;}
            }
            if(observed=="ack"&&expected==""&&active&&!acked&&good&&Str30(r,"user")!="") {
                ack++;acked=true;
            } else if(observed!=expected)issues.Add(new{ms,expected,observed});
        }
        if(prev<0)throw new ArgumentException("no rows");
        return Json(new{on,off,ack,bad,active,pending=!active&&start.HasValue,issues});
    }

    [McpServerTool(Name="wincc_sample_check",ReadOnly=true),Description("Сценарий для samples из runtime_observe. expected содержит имя → массив значений по времени. null означает плохое качество или пропуск. goodCodes задайте явно.")]
    public static string Samples30(JsonElement samples,JsonElement expected,int[] goodCodes,double tolerance=0) {
        var data=Rows30(samples).ToArray();
        if(data.Length==0||goodCodes.Length==0||tolerance<0||!double.IsFinite(tolerance))throw new ArgumentException("samples / codes / tolerance");
        var failures=new List<object>();int checks=0,missing=0,bad=0,zeros=0;
        foreach(var pair in expected.EnumerateObject()) {
            var wants=Rows30(pair.Value).ToArray();
            if(wants.Length!=data.Length)throw new ArgumentException("sample count mismatch");
            for(int i=0;i<data.Length;i++) {
                var want=wants[i]; checks++;
                if(!data[i].GetProperty("tags").TryGetProperty(pair.Name,out var t)){
                    missing++;if(want.ValueKind!=JsonValueKind.Null)failures.Add(new{pair.Name,i,reason="missing"});continue;
                }
                if(!t.TryGetProperty("quality",out var q)||q.ValueKind!=JsonValueKind.Number||!q.TryGetInt32(out var code)||!goodCodes.Contains(code)){
                    bad++;if(want.ValueKind!=JsonValueKind.Null)failures.Add(new{pair.Name,i,reason="quality"});continue;
                }
                var v=t.GetProperty("value");
                if(v.ValueKind==JsonValueKind.Number&&v.GetDouble()==0)zeros++;
                if(want.ValueKind==JsonValueKind.Null || !(want.ValueKind==JsonValueKind.Number&&v.ValueKind==JsonValueKind.Number?
                    Math.Abs(want.GetDouble()-v.GetDouble())<=tolerance:JsonElement.DeepEquals(want,v)))
                    failures.Add(new{pair.Name,i,reason="value or unexpected good quality"});
            }
        }
        if(checks==0)throw new ArgumentException("expected");
        return Json(new{checks,missing,bad,zeros,failures,passed=failures.Count==0});
    }

    [McpServerTool(Name="wincc_project_manifest",ReadOnly=true),Description("SHA-256 файлов инженерного проекта по типам inventory. baseline — прежний объект hashes. Не включает базы SQL и не заменяет резервную копию.")]
    public static string Manifest30(string project,JsonElement? baseline=null) {
        string dir=Root(project);
        var hashes=Files(dir).ToDictionary(f=>Path.GetRelativePath(dir,f),FileDigest,Fold30);
        var prior=baseline?.EnumerateObject().ToDictionary(x=>x.Name,x=>x.Value.GetString(),Fold30);
        return Json(new{hashes,added=prior==null?null:hashes.Keys.Except(prior.Keys,Fold30),
            removed=prior?.Keys.Except(hashes.Keys,Fold30),
            changed=prior==null?null:hashes.Keys.Where(k=>prior.TryGetValue(k,out var old)&&!Fold30.Equals(hashes[k],old))});
    }

    [McpServerTool(Name="wincc_project_tag_audit",ReadOnly=true),Description("Аудит всего каталога одной открытой инженерной копии за один вызов Tag Management. Без записи.")]
    public static string LiveTags30(string project) {
        LabProject(project);
        return Tags30(JsonSerializer.Deserialize<JsonElement>(TagWork(project,"audit30")));
    }

    [McpServerTool(Name="wincc_runtime_check",ReadOnly=true),Description("Проверить сценарий значений в работающей копии. expected = имя тега → массив, null означает отсутствие достоверных данных. Явные goodCodes, до 32 тегов и 12 снимков кэша за 20 секунд.")]
    public static async Task<string> LiveCheck30(string project,JsonElement expected,int[] goodCodes,int intervalMs=1000,double tolerance=0) {
        LabProject(project);
        var columns=expected.EnumerateObject().ToArray();
        if(columns.Length==0||columns.Length>32||goodCodes.Length==0||!double.IsFinite(tolerance)||tolerance<0)
            throw new ArgumentException("columns / goodCodes / tolerance");
        int count=columns[0].Value.GetArrayLength();
        if(columns.Any(c=>c.Value.GetArrayLength()!=count))throw new ArgumentException("sample count mismatch");
        var names=columns.Select(c=>c.Name).ToArray();
        var samples=JsonSerializer.Deserialize<JsonElement>(await RuntimeObserve(project,tags:names,samples:count,intervalMs:intervalMs)).GetProperty("samples");
        var comparison=JsonSerializer.Deserialize<JsonElement>(Samples30(samples,expected,goodCodes,tolerance));
        return Json(new{samples,comparison});
    }
}
