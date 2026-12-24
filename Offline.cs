using System.ComponentModel;
using System.IO.Compression;
using System.Text;
using System.Text.Json;
using System.Security.Cryptography;
using Microsoft.VisualBasic.FileIO;
using ModelContextProtocol.Server;

static partial class Classic
{
    [McpServerTool(Name="wincc_check_tags",ReadOnly=true),Description("Сверить статические ссылки со списком тегов из CSV/TSV в папке проекта. csv — относительный путь, column — заголовок имён тегов, separator — ; , или tab. Проверка регистра точная.")]
    public static string Check(string project,string csv,string column,string separator=";",int offset=0){
        string root=Root(project);
        if(separator=="tab") separator="\t";
        if(separator is not (";" or "," or "\t")) throw new ArgumentException("Недопустимый разделитель");
        var file=Directory.EnumerateFiles(root,"*",new EnumerationOptions{RecurseSubdirectories=true,AttributesToSkip=FileAttributes.ReparsePoint,IgnoreInaccessible=false})
            .FirstOrDefault(f=>Ext(f) is ".csv" or ".tsv" && Path.GetRelativePath(root,f).Equals(csv.Replace('/','\\'),StringComparison.OrdinalIgnoreCase))
            ?? throw new ArgumentException("Укажите CSV или TSV внутри проекта");
        using var parser=new TextFieldParser(new StringReader(Read(file)));
        parser.SetDelimiters(separator);
        var header=parser.ReadFields()??throw new ArgumentException("Пустой CSV");
        if(header.Count(h=>h==column)!=1) throw new ArgumentException("Проверьте имя столбца и разделитель");
        int idx=Array.IndexOf(header,column);
        var dict=new Dictionary<string,int>();
        while(!parser.EndOfData){
            var fields=parser.ReadFields();
            if(fields==null||fields.Length!=header.Length||string.IsNullOrWhiteSpace(fields[idx]))
                throw new InvalidDataException("Строка с пропуском или неверным числом полей");
            dict[fields[idx]]=dict.GetValueOrDefault(fields[idx])+1;
        }
        var skipped=new List<Skip>();
        IEnumerable<object> Issues(){
            foreach(var item in dict.Where(p=>p.Value>1)) yield return new{status="duplicate",tag=item.Key,count=item.Value};
            foreach(var r in Scan(root,skipped)) if(!dict.ContainsKey(r.tag)) yield return new{status="not_in_csv",r.tag,r.path,r.line};
        }
        var page=JsonSerializer.Deserialize<JsonElement>(Page(Issues(),offset,skipped));
        return Json(new{uniqueTags=dict.Count,issues=page});
    }
    static string Digest(byte[] b)=>Convert.ToHexString(SHA256.HashData(b));
    record Change(string path,string encoding,string before,string after,int count,int[] lines);
    static string Rename(string project,string oldTag,string newTag,string? expected,int offset){
        if(new[]{oldTag,newTag}.Any(t=>string.IsNullOrWhiteSpace(t)||t.Length>255||t.Any(c=>char.IsControl(c)||c is '"' or '\\'))||oldTag==newTag)
            throw new ArgumentException("Нужны два разных имени без кавычек и обратной косой черты");
        ArgumentOutOfRangeException.ThrowIfNegative(offset);
        var root=Root(project);
        var skipped=new List<Skip>();
        var changes=new List<Change>();
        var data=new List<byte[]>();
        long sum=0;
        int existing=0;
        foreach(var file in Files(root).Where(f=>scripts.Contains(Ext(f)))){
            string path=Path.GetRelativePath(root,file);
            Document doc;
            try{doc=Decode(file);}catch(Exception e) when(e is IOException or UnauthorizedAccessException or DecoderFallbackException){
                skipped.Add(new(path,e.Message));continue;
            }
            var refs=Parse(path,doc.Text).ToList();
            existing+=refs.Count(r=>r.tag==newTag);
            var hits=refs.Where(r=>r.tag==oldTag).ToList();
            if(hits.Count==0)continue;
            if(doc.Bom.Length==0 && doc.Raw.All(b=>b<128) && newTag.Any(c=>c>127))
                throw new InvalidDataException("Для вставки кириллицы в ASCII требуется уточнить кодировку файла "+path);
            var result=new StringBuilder();
            int pos=0;
            foreach(var r in hits){
                result.Append(doc.Text,pos,r.index-pos).Append(newTag);
                pos=r.index+oldTag.Length;
            }
            result.Append(doc.Text,pos,doc.Text.Length-pos);
            byte[] bytes=[..doc.Bom,..doc.Codec.GetBytes(result.ToString())];
            if((sum+=bytes.Length)>67108864) throw new IOException("Изменения превышают 64 МиБ");
            changes.Add(new(path,doc.Codec.WebName,Digest(doc.Raw),Digest(bytes),hits.Count,hits.Select(h=>h.line).ToArray()));
            data.Add(bytes);
        }
        var manifest=JsonSerializer.SerializeToUtf8Bytes(new{oldTag,newTag,changes,skipped,existing});
        var planId=Digest(manifest);
        string? archive=null;
        if(expected!=null){
            if(expected!=planId||changes.Count==0) throw new InvalidOperationException("План пуст или изменился");
            var dir=Path.Combine(System.Environment.GetFolderPath(System.Environment.SpecialFolder.LocalApplicationData),"WinCC.Mcp","Patches");
            if(dir.StartsWith(root+"\\",StringComparison.OrdinalIgnoreCase)||dir.Equals(root,StringComparison.OrdinalIgnoreCase))throw new IOException("Каталог пакетов внутри проекта");
            Directory.CreateDirectory(dir);
            archive=Path.Combine(dir,Guid.NewGuid().ToString("N")+".zip");
            using var stream=new FileStream(archive,FileMode.CreateNew,FileAccess.Write);
            using var zip=new ZipArchive(stream,ZipArchiveMode.Create);
            void Put(string path,byte[] body){
                using var dest=zip.CreateEntry(path).Open();
                dest.Write(body);
            }
            Put("manifest.json",manifest);
            for(int i=0;i<data.Count;i++)Put("scripts/"+changes[i].path.Replace('\\','/'),data[i]);
        }
        return Json(new{planId,archive,existing,files=changes.Count,replacements=changes.Sum(x=>x.count),
            changes=changes.Skip(offset).Take(50).Select(x=>new{x.path,x.encoding,x.count,lines=x.lines.Take(100)}),
            skippedCount=skipped.Count,skipped=skipped.Take(50)});
    }
    [McpServerTool(Name="wincc_plan_rename",ReadOnly=true),Description("План замены точного имени тега только в статических вызовах скриптов. existing — число обращений к новому имени. Без записи.")]
    public static string Plan(string project,string oldTag,string newTag,int offset=0)=>Rename(project,oldTag,newTag,null,offset);

    [McpServerTool(Name="wincc_export_rename",ReadOnly=false,Destructive=false),Description("Создать отдельный ZIP изменённых скриптов и manifest.json по planId из wincc_plan_rename. Не меняет проект и базу тегов.")]
    public static string Export(string project,string oldTag,string newTag,string planId)=>Rename(project,oldTag,newTag,planId??throw new ArgumentNullException(),0);
}
