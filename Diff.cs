using System.ComponentModel;
using ModelContextProtocol.Server;
static partial class Classic
{
    static string ScriptFile(string project,string path){
        var root=Root(project);
        return Files(root).FirstOrDefault(f=>scripts.Contains(Ext(f))&&Path.GetRelativePath(root,f).Equals(path.Replace('/','\\'),StringComparison.OrdinalIgnoreCase))
            ?? throw new ArgumentException("Скрипт отсутствует в каталоге проекта");
    }
    [McpServerTool(Name="wincc_script_diff",ReadOnly=true),Description("Построчные отличия скриптов двух копий .mcp по относительному пути path. При переименовании задайте otherPath. Без учёта типа перевода строки.")]
    public static string Diff(string project,string otherProject,string path,string otherPath="",int offset=0){
        var left=Decode(ScriptFile(project,path));
        var right=Decode(ScriptFile(otherProject,otherPath==""?path:otherPath));
        string[] a=left.Text.ReplaceLineEndings("\n").Split('\n'), b=right.Text.ReplaceLineEndings("\n").Split('\n');
        int start=0,m=a.Length,n=b.Length;
        while(start<m&&start<n&&a[start]==b[start])start++;
        while(m>start&&n>start&&a[m-1]==b[n-1]){m--;n--;}
        if((long)(m-start+1)*(n-start+1)>8000000)throw new InvalidDataException("Слишком большой фрагмент для точного сравнения");
        var lengths=new int[m-start+1,n-start+1];
        for(int i=m-1;i>=start;i--)
            for(int j=n-1;j>=start;j--){
                int x=i-start,y=j-start;
                lengths[x,y]=a[i]==b[j]?lengths[x+1,y+1]+1:Math.Max(lengths[x+1,y],lengths[x,y+1]);
            }
        IEnumerable<object> Rows(){
            int i=start,j=start;
            while(i<m||j<n){
                if(i<m&&j<n&&a[i]==b[j]){i++;j++;continue;}
                bool del=i<m&&(j==n||lengths[i-start+1,j-start]>=lengths[i-start,j-start+1]);
                int line=del?++i:++j;
                string s=del?a[i-1]:b[j-1];
                yield return new{action=del?"removed":"added",line,text=s[..Math.Min(500,s.Length)],truncated=s.Length>500};
            }
        }
        return Json(new{before=left.Codec.WebName,after=right.Codec.WebName,identicalBytes=left.Raw.AsSpan().SequenceEqual(right.Raw),
            changes=System.Text.Json.JsonSerializer.Deserialize<System.Text.Json.JsonElement>(Page(Rows(),offset,[]))});
    }
}
