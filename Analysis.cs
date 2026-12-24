using System.ComponentModel;
using System.Text;
using System.Text.RegularExpressions;
using System.Security.Cryptography;
using ModelContextProtocol.Server;

static partial class Classic
{
    record Document(string Text, Encoding Codec, byte[] Bom, byte[] Raw);
    static Document Decode(string file)
    {
        using var stream=File.OpenRead(file);
        if(stream.Length>4194304) throw new IOException("Больше 4 МиБ");
        byte[] bytes=new byte[stream.Length];
        stream.ReadExactly(bytes);
        Encoding codec=new UTF8Encoding(false,true);
        byte[] bom=[];
        foreach(var enc in new Encoding[]{new UTF32Encoding(false,true,true),new UTF32Encoding(true,true,true),
            new UTF8Encoding(true,true),new UnicodeEncoding(false,true,true),new UnicodeEncoding(true,true,true)})
            if(bytes.AsSpan().StartsWith(enc.GetPreamble())) {codec=enc;bom=enc.GetPreamble();break;}
        string s;
        try {s=codec.GetString(bytes,bom.Length,bytes.Length-bom.Length);}
        catch(DecoderFallbackException) {
            if(bom.Length>0) throw new IOException("Повреждённый Unicode");
            codec=Encoding.GetEncoding(1251,EncoderFallback.ExceptionFallback,DecoderFallback.ExceptionFallback);
            s=codec.GetString(bytes);
        }
        if(s.Any(c=>char.IsControl(c)&&!char.IsWhiteSpace(c)) || !codec.GetBytes(s).AsSpan().SequenceEqual(bytes.AsSpan(bom.Length)))
            throw new IOException("Двоичный формат или неоднозначная кодировка");
        return new(s,codec,bom,bytes);
    }
    record Ref(string tag,string path,int line,int column,string operation,int index);
    record Skip(string path,string reason);
    static readonly Regex Calls=new(@"(?i)\b(?<op>Tags(?:\.Item)?|(?:Get|Set)Tag\w*)\s*\(\s*(?<arg>""[^""\r\n]+"")\s*(?=[,)])",RegexOptions.CultureInvariant);
    static readonly Regex CToken=new("""//[^\r\n]*|/\*[\s\S]*?(?:\*/|\z)|'(?:\\.|[^'\\\r\n])*'|"(?<str>(?:\\.|[^"\\\r\n])*)" """.TrimEnd());
    static readonly Regex VToken=new("""(?i)'[^\r\n]*|(?:^|:)[ \t]*rem\b[^\r\n]*|"(?<str>(?:""|[^"\r\n])*)" """.TrimEnd(),RegexOptions.Multiline);
    static IEnumerable<Ref> Parse(string path,string text,bool screens=false)
    {
        var tokens=Ext(path) is ".vbs" or ".bas" or ".bmo" or ".bac"?VToken:CToken;
        var mask=text.ToCharArray();
        var literals=new Dictionary<int,string>();
        foreach(Match m in tokens.Matches(text)){
            if(m.Groups["str"].Success) literals.Add(m.Index,m.Groups["str"].Value);
            for(int j=m.Index;j<m.Index+m.Length;j++) if(mask[j]!='\r'&&mask[j]!='\n') mask[j]=' ';
        }
        int n=1,pos=0,start=0;
        Ref Make(int i,string op){
            while(pos<i){
                if(text[pos]=='\n'||(text[pos]=='\r'&&text[pos+1]!='\n')){n++;start=pos+1;}
                pos++;
            }
            return new(literals[i],path,n,i-start+2,op,i+1);
        }
        if(screens){
            foreach(var (i,v) in literals)
                if(v.EndsWith(".pdl",StringComparison.OrdinalIgnoreCase)) yield return Make(i,"PDL");
            yield break;
        }
        foreach(var i in literals.Keys) {mask[i]='"';mask[i+literals[i].Length+1]='"';}
        foreach(Match m in Calls.Matches(new string(mask))){
            int i=m.Groups["arg"].Index;
            if(literals.ContainsKey(i)) yield return Make(i,m.Groups["op"].Value);
        }
    }
    static IEnumerable<Ref> Scan(string root,List<Skip> skipped,bool screens=false){
        foreach(var file in Files(root).Where(f=>scripts.Contains(Ext(f)))){
            string path=Path.GetRelativePath(root,file),s;
            try{s=Read(file);}catch(Exception e) when(e is IOException or UnauthorizedAccessException or DecoderFallbackException){
                skipped.Add(new(path,e.Message));continue;
            }
            foreach(var hit in Parse(path,s,screens)) yield return hit;
        }
    }
    static string Page<T>(IEnumerable<T> rows,int offset,List<Skip> skipped){
        ArgumentOutOfRangeException.ThrowIfNegative(offset);
        int total=0;
        var hits=new List<T>();
        foreach(var row in rows) if(total++>=offset&&hits.Count<100) hits.Add(row);
        return Json(new{total,hits,skippedCount=skipped.Count,skipped=skipped.Take(50)});
    }
    [McpServerTool(Name="wincc_find_tags",ReadOnly=true),Description("Статические вызовы Tags, GetTag*, SetTag* в текстовых скриптах. Строки и столбцы с единицы. project — полный путь к .mcp.")]
    public static string Tags(string project,string filter="",int offset=0){
        var skip=new List<Skip>();
        return Page(Scan(Root(project),skip).Where(r=>r.tag.Contains(filter,StringComparison.OrdinalIgnoreCase)),offset,skip);
    }
    [McpServerTool(Name="wincc_screen_refs",ReadOnly=true),Description("Сопоставить строки *.pdl в текстовых скриптах с файлами проекта по имени. missingOnly оставляет отсутствующие и неоднозначные ссылки.")]
    public static string Screens(string project,bool missingOnly=false,int offset=0){
        string root=Root(project);
        var skip=new List<Skip>();
        var names=Files(root).Where(f=>Ext(f)==".pdl").ToLookup(f=>Path.GetFileName(f),StringComparer.OrdinalIgnoreCase);
        var rows=Scan(root,skip,true).Select(r=>{
            var paths=names[Path.GetFileName(r.tag)].Select(f=>Path.GetRelativePath(root,f)).ToArray();
            return new{screen=r.tag,r.path,r.line,status=paths.Length switch{0=>"missing",1=>"found",_=>"ambiguous"},matches=paths.Take(10)};
        });
        return Page(rows.Where(r=>!missingOnly||r.status!="found"),offset,skip);
    }
    static string Hash(string file){
        using var stream=File.OpenRead(file);
        return Convert.ToHexString(SHA256.HashData(stream));
    }
    [McpServerTool(Name="wincc_compare",ReadOnly=true),Description("Сравнить два проекта .mcp по SHA-256 известных файлов, включая PDL и скрипты. Содержимое баз SQL не анализируется.")]
    public static string Compare(string project,string otherProject,int offset=0){
        var cmp=StringComparer.OrdinalIgnoreCase;
        Dictionary<string,string> Index(string root)=>Files(root).ToDictionary(f=>Path.GetRelativePath(root,f),f=>f,cmp);
        var a=Index(Root(project));var b=Index(Root(otherProject));
        var skip=new List<Skip>();
        IEnumerable<object> Changes(){
            foreach(string path in a.Keys.Union(b.Keys,cmp).OrderBy(x=>x,cmp)){
                string? before,after;
                try{before=a.ContainsKey(path)?Hash(a[path]):null;after=b.ContainsKey(path)?Hash(b[path]):null;}
                catch(Exception e) when(e is IOException or UnauthorizedAccessException){skip.Add(new(path,e.Message));continue;}
                if(before!=after) yield return new{path,status=before==null?"added":after==null?"removed":"modified",before,after};
            }
        }
        return Page(Changes(),offset,skip);
    }
}
