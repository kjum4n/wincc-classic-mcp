using System.Text;
using ModelContextProtocol;
static partial class Classic {
    static readonly string BacConfig="UsedVBSModules.cvb";
    static string IndexPath(string project)=>Path.Combine(Path.GetDirectoryName(project)!,"Config",BacConfig);
    static string IndexEntry(string file)=>@"scriptact\"+file.ToLowerInvariant();
    static string IndexText(string path){
        if(!Directory.Exists(Path.GetDirectoryName(path)))return "";
        GuardGlobal(path);
        if(!File.Exists(path))return "";
        var b=File.ReadAllBytes(path);
        if(b.Length<2||b[0]!=255||b[1]!=254)throw new IOException("Неизвестный формат UsedVBSModules.cvb");
        var s=VbUnicode.GetString(b,2,b.Length-2);
        if(s.Contains('\0'))throw new IOException("Некорректный CVB");
        return s;
    }
    static bool Registered(string text,string file)=>text.Split('\n').Any(x=>x.Trim().Equals(IndexEntry(file),StringComparison.OrdinalIgnoreCase));
    static string UpdateIndex(string text,string file,bool enabled){
        if(Registered(text,file)==enabled)return text;
        if(enabled)return text+(text.Length==0||text.EndsWith('\n')?"":"\r\n")+IndexEntry(file)+"\r\n";
        return string.Join("\n",text.Split('\n').Where(x=>!x.Trim().Equals(IndexEntry(file),StringComparison.OrdinalIgnoreCase)));
    }
    static void CheckNative(GTime[] ts){
        if(ts.Length>16)throw new McpException("До 16 триггеров BAC");
        var names=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach(var t in ts){
            if(t==null||string.IsNullOrWhiteSpace(t.name)||t.name.Length>64||t.name.Any(char.IsControl)||!names.Add(t.name)||
                !ValidDate(t)||t.type is not (1 or 2 or 12 or 64 or 128 or 256 or 512 or 1024)||t.tag==null||t.day is <0 or >6||
                t.hour is <0 or >23||t.minute is <0 or >59||t.second is <0 or >59||
                t.type!=256&&t.day!=0||t.type==64&&t.hour!=0||
                (t.type<=2?(t.hour+t.minute+t.second!=0||t.cycleType!=1||t.cycle is <1 or >15):
                    t.cycleType!=0||t.cycle!=0)||
                (t.type==1?(string.IsNullOrWhiteSpace(t.tag)||t.tag.Length>128||t.tag.Any(char.IsControl)):t.tag!=""))
                throw new McpException("Ошибка имени, типа, тега или времени триггера BAC");
        }
    }
    static void WriteNative(BinaryWriter w,GTime[] ts,bool oldEncoding=false){
        CheckNative(ts);
        w.Write(ts.Length);
        foreach(var t in ts){
            w.Write(2);w.Write(t.name.Length+1);w.Write(VbUnicode.GetBytes(t.name+"\0"));
            // CTrigger v2: Runtime stores ordinal codes, not AP_TT_* masks.
            // Use a valid Sunday-based SYSTEMTIME even for hourly triggers.
            if(t.type>2){
                w.Write(108);w.Write(3);w.Write(0);w.Write(0);
                int ordinal=CalendarOrdinal(t.type);
                var date=CalendarDate(t);
                if(oldEncoding&&t.type is not (64 or 128 or 256))throw new IOException("Legacy BAC");
                w.Write(24);w.Write(0);w.Write(oldEncoding?t.type:ordinal);
                foreach(int field in new[]{oldEncoding?0:date.Year,oldEncoding?0:date.Month,(int)date.DayOfWeek,oldEncoding?0:date.Day,t.hour,t.minute,t.second,0})w.Write((ushort)field);
                w.Write(new byte[16]);
                continue;
            }
            w.Write(60);
            var b=new byte[t.type==1?302:32];
            b[0]=(byte)t.type;b[4]=1;b[8]=(byte)t.cycle;
            if(t.type==1){b[16]=2;VbUnicode.GetBytes(t.tag).CopyTo(b,24);}
            w.Write(b);
        }
    }
    // Accept only a complete known record, including reserved fields. No lossy rewrite.
    static GTime[] ReadNative(byte[] raw,int offset)=>ReadNative(raw,offset,out _);
    static GTime[] ReadNative(byte[] raw,int offset,out bool oldEncoding){
        oldEncoding=false;
        if(raw.Length==offset)return [];
        using var r=new BinaryReader(new MemoryStream(raw,offset,raw.Length-offset));
        int count=r.ReadInt32();
        if(count is <0 or >16)throw new IOException("Неизвестное число триггеров BAC");
        var ts=new GTime[count];
        for(int i=0;i<count;i++){
            if(r.ReadInt32()!=2)throw new IOException("Версия триггера BAC");
            int size=r.ReadInt32();
            if(size is <2 or >65)throw new IOException("Имя триггера BAC");
            string name=VbUnicode.GetString(r.ReadBytes(size*2)).TrimEnd('\0');
            r.ReadInt32();
            int kind=r.ReadInt32();
            if(kind==3){
                r.ReadInt32();r.ReadInt32();
                if(r.ReadInt32()!=24||r.ReadInt32()!=0)throw new IOException("PAS_TRIGGER_TIME");
                int code=r.ReadInt32();
                if(code is 64 or 128 or 256)oldEncoding=true;
                int type=code switch{15=>64,16=>128,17=>256,18=>512,19=>1024,12 or 64 or 128 or 256=>code,_=>throw new IOException("Тип календаря BAC")};
                int year=r.ReadUInt16(),month=r.ReadUInt16(),weekday=r.ReadUInt16(),dom=r.ReadUInt16();
                ts[i]=new(name,type,r.ReadUInt16(),r.ReadUInt16(),r.ReadUInt16(),type==256?weekday:0,
                    dayOfMonth:type is 12 or 512 or 1024?dom:0,month:type is 12 or 1024?month:0,year:type==12?year:0);
                r.ReadUInt16();r.BaseStream.ReadExactly(new byte[16]);
                continue;
            }
            var b=r.ReadBytes(kind switch{1=>298,2=>28,_=>throw new IOException("Тип триггера BAC")});
            ts[i]=new(name,kind,cycle:b[4],cycleType:b[0],tag:kind==1?VbUnicode.GetString(b,20,258).TrimEnd('\0'):"");
        }
        using var test=new MemoryStream();
        using(var w=new BinaryWriter(test))WriteNative(w,ts,oldEncoding);
        if(!raw.AsSpan(offset).SequenceEqual(test.ToArray()))throw new IOException("Неизвестные поля BAC. Изменение запрещено.");
        return ts;
    }
    static GTime[] NativeFile(string path)=>NativeFile(path,out _);
    static GTime[] NativeFile(string path,out bool oldEncoding){
        var b=File.ReadAllBytes(path);
        return ReadNative(b,76+BitConverter.ToInt32(b,8),out oldEncoding);
    }
}
