using System.Diagnostics;
using System.Text.RegularExpressions;
using System.Text.Json;
using System.ComponentModel;
using ModelContextProtocol.Server;
using Microsoft.VisualBasic.FileIO;

static partial class Classic
{
    static int SelectSdk(params string?[] products)
    {
        int selected=0;
        foreach(var product in products){
            var match=Regex.Match(product??"", @"^\s*[vV]?8\.([01])(?=$|[.\s,])");
            if(!match.Success)return 0;
            int current=80+int.Parse(match.Groups[1].Value);
            if(selected!=0&&selected!=current)return 0;
            selected=current;
        }
        return selected;
    }

    static string? Product(string name){
        string path=Path.Combine(Bin,name);
        return File.Exists(path)?FileVersionInfo.GetVersionInfo(path).ProductVersion:null;
    }

    public static int TestRouter(){
        (int expected,string?[] inputs)[] cases=[
            (80,["V8.0","V8.0"]), (81,["V8.1","V8.1"]), (80,["8.0.1","V8.0 Update 10"]),
            (81,["V8.1","8.1.2"]), (0,["V8.0","V8.1"]), (0,["V8.1",null]),
            (0,["8.10","8.10"]),(0,["V8.2","V8.2"]),(0,["V8.0","V8.0","V8.1"]),(0,[])
        ];
        foreach(var test in cases)
            if(SelectSdk(test.inputs)!=test.expected)throw new InvalidDataException("router");
        Console.WriteLine($"PASS {cases.Length} routing cases");
        return 0;
    }

    [McpServerTool(Name="wincc_designer_reference",ReadOnly=true),Description("Сохранённый справочник Graphics Designer 8.1. Работает без WinCC. При compare=true сверяет с установленной версией. По 100 строк.")]
    public static async Task<string> Reference(string filter="",bool compare=false,int offset=0){
        ArgumentOutOfRangeException.ThrowIfNegative(offset);
        if(filter.Length>512||filter.Contains('\0'))throw new ArgumentException("Недопустимый фильтр");
        string file=Path.Combine(AppContext.BaseDirectory,"GraphicsDesigner-8.1.csv");
        if(!File.Exists(file))return Json(new{ok=false,stage="missing_reference"});
        var saved=new List<ApiRow>();
        using var csv=new TextFieldParser(file);
        csv.SetDelimiters(";");
        csv.ReadFields();
        while(!csv.EndOfData){
            var fields=csv.ReadFields()!;
            if((fields[0]+"."+fields[1]).Contains(filter,StringComparison.OrdinalIgnoreCase))
                saved.Add(new(fields[0],fields[1],int.Parse(fields[2]),int.Parse(fields[3]),int.Parse(fields[4])));
        }
        if(!compare)return Json(new{ok=true,source="snapshot 8.1",total=saved.Count,items=saved.Skip(offset).Take(100)});
        var live=new List<ApiRow>();
        var version=Product("grafexe.exe");
        while(true){
            var page=await Request("designer",filter:filter,offset:live.Count);
            if(!page.GetProperty("ok").GetBoolean())return page.GetRawText();
            if(page.GetProperty("errors").GetInt32()!=0||version!=Product("grafexe.exe"))
                return Json(new{ok=false,stage="incomplete_catalog"});
            var rows=page.GetProperty("items").Deserialize<ApiRow[]>()!;
            live.AddRange(rows);
            if(live.Count>=page.GetProperty("total").GetInt32())break;
            if(rows.Length==0||live.Count>50000)return Json(new{ok=false,stage="pagination_error"});
        }
        var diff=saved.Except(live).Select(row=>new{side="snapshot_only",row})
            .Concat(live.Except(saved).Select(row=>new{side="installed_only",row})).ToArray();
        return Json(new{ok=true,source="snapshot 8.1",installed=version,snapshotCount=saved.Count,liveCount=live.Count,total=diff.Length,items=diff.Skip(offset).Take(100)});
    }
    record ApiRow(string type,string member,int invoke,int dispid,int parameters);
}
