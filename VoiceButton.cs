using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Automation;
using Microsoft.Win32;
using System.IO.Pipes;
using System.Security.Principal;

// Scope: one verified Windows Skydive process. Never scan the general desktop
// or interact with a permission prompt, a usage limit, or the main ChatGPT app.
internal static class VoiceButton
{
    const string MicKey = @"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone\OpenAI.Codex_2p2nqsd0c76g0";
    delegate bool EnumFn(IntPtr hwnd, IntPtr arg);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumFn callback, IntPtr arg);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr hwnd);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hwnd, out uint pid);

    internal static bool IsStart(string id, string name, string help)
    {
        // Help text may veto a match, but can never select a button.
        string value = ((name ?? "")+" "+(help ?? "")).Trim().ToLowerInvariant();
        if (value.Contains("mute") || value.Contains("stop") || value.Contains("listening") ||
            value.Contains("pause") || value.Contains("continue") || value.Contains("resume") ||
            value.Contains("음소거") || value.Contains("종료") || value.Contains("중지") ||
            value.Contains("끄기") || value.Contains("계속") || value.Contains("듣는 중")) return false;
        if (value.Contains("permission") || value.Contains("허용") || value.Contains("allow ") ||
            value.Contains("consent") || value.Contains("동의")) return false;
        long generatedId;
        if (!String.IsNullOrEmpty(id) && !String.Equals(id,"Mic",StringComparison.OrdinalIgnoreCase)
            && !Int64.TryParse(id,out generatedId)) return false;
        string n=(name??"").Trim().ToLowerInvariant().Replace("스카이다이브","skydive");
        return n=="speak to skydive, share your screen" || n=="speak to skydive" ||
               n=="skydive에 말하기, 화면 공유" || n=="skydive에 말하기" ||
               n=="skydive와 대화하기, 화면 공유" || n=="skydive에 말하기 및 화면 공유";
    }

    static bool Recording()
    {
        using (var key = Registry.CurrentUser.OpenSubKey(MicKey)) {
            return key != null && Convert.ToInt64(key.GetValue("LastUsedTimeStart",0)) > 0 &&
                   Convert.ToInt64(key.GetValue("LastUsedTimeStop",-1)) == 0;
        }
    }

    static bool WindowOf(IntPtr h, int id, bool includeMinimized=false) {
        uint actual;
        return GetWindowThreadProcessId(h,out actual)!=0 && actual==id && IsWindowVisible(h) &&
               (includeMinimized || !IsIconic(h));
    }

    static bool EmptyEditor(AutomationElement field) {
        if(field==null || field.Current.IsOffscreen || !field.Current.IsEnabled) return false;
        object pattern;
        if(field.TryGetCurrentPattern(ValuePattern.Pattern,out pattern))
            return ((ValuePattern)pattern).Current.Value=="";
        if(field.TryGetCurrentPattern(TextPattern.Pattern,out pattern)) {
            string first=((TextPattern)pattern).DocumentRange.GetText(2);
            return first=="" || first=="\r" || first=="\r\n";
        }
        return false;
    }

    internal static int Scan(int id, Func<bool> stillAllowed, bool probe=false, bool requireEmpty=false)
    {
        var handles = new List<IntPtr>();
        EnumWindows(delegate(IntPtr h,IntPtr arg){
            if(WindowOf(h,id)) handles.Add(h);
            return true;
        },IntPtr.Zero);
        AutomationElement button = null;
        AutomationElement editor = null;
        IntPtr owner = IntPtr.Zero;
        int result = 20;
        foreach(var h in handles) {
            try {
                var root = AutomationElement.FromHandle(h);
                if(root==null || root.Current.ProcessId!=id) continue;
                object wp;
                if(root.TryGetCurrentPattern(WindowPattern.Pattern,out wp) &&
                   ((WindowPattern)wp).Current.IsModal) return 22;
                bool composer = false;
                var edits=root.FindAll(TreeScope.Descendants,
                    new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Edit));
                foreach(AutomationElement edit in edits) {
                    var ev=edit.Current;
                    if(ev.ProcessId==id && !ev.IsOffscreen && ev.IsEnabled &&
                       (ev.AutomationId=="TaskText" || ev.Name=="Control computer" ||
                        ev.Name=="컴퓨터 제어" || ev.Name=="컴퓨터 조작")) {
                        if(editor!=null && requireEmpty) return 22;
                        composer=true;
                        editor=edit;
                    }
                }
                var buttons = root.FindAll(TreeScope.Descendants,
                    new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Button));
                if(buttons.Count>0) result=21;
                foreach(AutomationElement e in buttons) {
                    var v=e.Current;
                    if (v.ProcessId!=id || v.IsOffscreen || !v.IsEnabled) continue;
                    if (!IsStart(v.AutomationId,v.Name,v.HelpText)) continue;
                    if (!composer && v.AutomationId!="Mic") continue;
                    if (button!=null) return 22;
                    button=e;
                    owner=h;
                }
            } catch(ElementNotAvailableException) { return 20; }
        }
        if(button==null) return result;
        object pattern;
        if (!button.TryGetCurrentPattern(InvokePattern.Pattern,out pattern)) return 23;
        if(!stillAllowed() || !WindowOf(owner,id)) return 24;
        var now=button.Current;
        if(!now.IsEnabled || now.IsOffscreen || now.ProcessId!=id ||
           !IsStart(now.AutomationId,now.Name,now.HelpText)) return 24;
        if(requireEmpty && (editor==null || editor.Current.ProcessId!=id || !EmptyEditor(editor))) return 43;
        if(!stillAllowed()) return 24;
        if(probe) return 0;
        // Never retry after Invoke, even on an ambiguous return.
        try { ((InvokePattern)pattern).Invoke(); return 0; }
        catch(Exception) { return 25; }
    }

    [DllImport("kernel32.dll")] static extern IntPtr OpenProcess(uint access, bool inherit, int pid);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode)] static extern bool QueryFullProcessImageName(IntPtr h, uint flags, System.Text.StringBuilder buf, ref uint size);
    [DllImport("kernel32.dll")] static extern bool GetProcessTimes(IntPtr h, out long created, out long exited, out long kernel, out long user);

    static bool IsTarget(Process p, double born) {
        // Reading the path and start time only needs PROCESS_QUERY_LIMITED_INFORMATION.
        IntPtr handle=OpenProcess(0x1000,false,p.Id);
        if(handle==IntPtr.Zero) return false;
        string path;
        try {
            uint size=32768;
            var buf=new System.Text.StringBuilder((int)size);
            long created, exited, kernel, user;
            if(!QueryFullProcessImageName(handle,0,buf,ref size) ||
               !GetProcessTimes(handle,out created,out exited,out kernel,out user) ||
               Double.IsNaN(born) || Math.Abs(created/10000000.0-11644473600.0-born)>.01) return false;
            path=buf.ToString();
        } finally {CloseHandle(handle);}
        string prefix=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),"WindowsApps","OpenAI.Codex_");
        return path.Split('\\').Length==8 && path.StartsWith(prefix,StringComparison.OrdinalIgnoreCase) &&
               path.EndsWith(@"__2p2nqsd0c76g0\app\resources\skydive\Skydive.exe",StringComparison.OrdinalIgnoreCase);
    }

    [DllImport("kernel32.dll",SetLastError=true)]
    static extern bool GetNamedPipeServerProcessId(IntPtr h, out uint id);
    [DllImport("kernel32.dll")]
    static extern bool PeekNamedPipe(IntPtr h,IntPtr data,uint size,IntPtr read,out uint available,IntPtr left);
    static bool Connected(NamedPipeClientStream pipe) {
        uint available;
        return pipe.IsConnected && PeekNamedPipe(pipe.SafePipeHandle.DangerousGetHandle(),
            IntPtr.Zero,0,IntPtr.Zero,out available,IntPtr.Zero) && available==0;
    }
    [DllImport("user32.dll",SetLastError=true)]
    static extern bool PostMessage(IntPtr h,uint message,IntPtr wParam,IntPtr lParam);
    [StructLayout(LayoutKind.Sequential)]
    struct XY { internal int x,y; }
    [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(XY point);
    static List<IntPtr> Windows(int pid) {
        var result=new List<IntPtr>();
        EnumWindows(delegate(IntPtr h,IntPtr arg) {
            if(WindowOf(h,pid)) result.Add(h);
            return true;
        },IntPtr.Zero);
        return result;
    }
    static int QuitMenu(Process p,double born,NamedPipeClientStream pipe) {
        // Request a context menu only on the Skydive editor. No global input.
        bool opened=false;
        foreach(var h in Windows(p.Id)) {
            var root=AutomationElement.FromHandle(h);
            if(root==null || root.Current.ProcessId!=p.Id) continue;
            object wp;
            if(root.TryGetCurrentPattern(WindowPattern.Pattern,out wp) &&
               ((WindowPattern)wp).Current.IsModal) return 22;
            var edit=root.FindFirst(TreeScope.Descendants,
                    new PropertyCondition(AutomationElement.AutomationIdProperty,"TaskText"));
            if(edit==null || edit.Current.ControlType!=ControlType.Edit ||
               edit.Current.ProcessId!=p.Id || !edit.Current.IsEnabled || edit.Current.IsOffscreen) continue;
            var r=edit.Current.BoundingRectangle;
            if(r.IsEmpty) continue;
            XY pt=new XY{x=(int)(r.X+r.Width/2),y=(int)(r.Y+r.Height/2)};
            var child=WindowFromPoint(pt);
            if(!WindowOf(child,p.Id) || !Connected(pipe) || !IsTarget(p,born)) return 41;
            opened=PostMessage(child,0x007b,child,new IntPtr((pt.y<<16)|(pt.x&65535)));
            break;
        }
        if(!opened) return 41;
        for(int i=0;i<6;i++) {
            Thread.Sleep(65);
            foreach(var h in Windows(p.Id)) {
                var root=AutomationElement.FromHandle(h);
                if(root==null || root.Current.ProcessId!=p.Id) continue;
                var quit=root.FindFirst(TreeScope.Descendants,
                    new PropertyCondition(AutomationElement.AutomationIdProperty,"ContextOff"));
                object invoke;
                if(quit==null || quit.Current.ProcessId!=p.Id || quit.Current.IsOffscreen ||
                   !quit.Current.IsEnabled || quit.Current.Name!="Quit Skydive" ||
                   !quit.TryGetCurrentPattern(InvokePattern.Pattern,out invoke)) continue;
                if(!IsTarget(p,born) || !Connected(pipe) || !WindowOf(h,p.Id)) return 24;
                ((InvokePattern)invoke).Invoke();
                return 0;
            }
        }
        return 41;
    }
    static int EndRemaining(Process p,double born,NamedPipeClientStream pipe) {
        using(var held=Process.GetProcessById(p.Id)) {
            // Hold the verified process handle through termination to avoid PID reuse.
            var handle=held.Handle;
            if(!IsTarget(held,born) || held.HasExited || !Connected(pipe)) return 24;
            held.Kill();
            return 0;
        }
    }
    [DllImport("user32.dll",CharSet=CharSet.Unicode)]
    static extern int GetClassName(IntPtr h,System.Text.StringBuilder buf,int length);
    static bool IsTaskbar(IntPtr h) {
        var buf=new System.Text.StringBuilder(160);
        return GetClassName(h,buf,buf.Capacity)>0 &&
            buf.ToString().StartsWith("OpenAI.Skydive.Taskbar.",StringComparison.Ordinal);
    }

    static int ValidateIdle(Process p,double born,NamedPipeClientStream pipe) {
        IntPtr bar=IntPtr.Zero;
        bool other=false;
        EnumWindows(delegate(IntPtr h,IntPtr a) {
            if(WindowOf(h,p.Id,true)) {
                if(IsTaskbar(h) && IsIconic(h) && bar==IntPtr.Zero) bar=h;
                else other=true;
            }
            return true;
        },IntPtr.Zero);
        if(other || bar==IntPtr.Zero || Recording() || !Connected(pipe) || !IsTarget(p,born)
           || !WindowOf(bar,p.Id,true) || !IsTaskbar(bar) || !IsIconic(bar)) return 24;
        // Validation only. The normal user process launches the registered
        // Skydive entry. SC_RESTORE auto-resumes voice with the editor focused.
        return 0;
    }

    [DllImport("user32.dll")] static extern IntPtr GetWindow(IntPtr h,uint relation);
    static string ClassName(IntPtr h) {
        var buf=new System.Text.StringBuilder(180);
        return GetClassName(h,buf,buf.Capacity)>0 ? buf.ToString() : "";
    }

    // The visible composer owns WinUI's native text host. Closing every
    // visible HWND destroys the independent input and status overlays.
    internal static IntPtr SingleComposer(IEnumerable<IntPtr> matches) {
        IntPtr found=IntPtr.Zero;
        foreach(var h in matches) {
            if(h==IntPtr.Zero || (found!=IntPtr.Zero && h!=found)) return IntPtr.Zero;
            found=h;
        }
        return found;
    }
    static IntPtr Composer(int id) {
        var owners=new List<IntPtr>();
        EnumWindows(delegate(IntPtr h,IntPtr arg) {
            uint pid;
            if(GetWindowThreadProcessId(h,out pid)==0 || pid!=id ||
               ClassName(h)!="NativeHWNDHost") return true;
            var owner=GetWindow(h,4); // GW_OWNER
            if(owner!=IntPtr.Zero && WindowOf(owner,id) &&
               ClassName(owner)=="WinUIDesktopWin32WindowClass")
                owners.Add(owner);
            return true;
        },IntPtr.Zero);
        return SingleComposer(owners);
    }
    static int ParkComposer(Process p,double born,NamedPipeClientStream pipe) {
        var main=Composer(p.Id);
        if(main==IntPtr.Zero || !Connected(pipe) || !IsTarget(p,born) ||
           Composer(p.Id)!=main || !WindowOf(main,p.Id)) return 42;
        // Only the composer receives WM_CLOSE. Let Skydive dismiss its own overlays.
        return PostMessage(main,0x10,IntPtr.Zero,IntPtr.Zero) ? 0 : 42;
    }
    static int CloseOwned(Process p,double born,NamedPipeClientStream pipe) {
        var handles=new List<IntPtr>();
        EnumWindows(delegate(IntPtr h,IntPtr arg) {
            if(WindowOf(h,p.Id,true)) handles.Add(h);
            return true;
        },IntPtr.Zero);
        bool sent=false;
        foreach(IntPtr h in handles) {
            if(!IsTarget(p,born) || !WindowOf(h,p.Id,true) || !Connected(pipe)) continue;
            if(PostMessage(h,0x10,IntPtr.Zero,IntPtr.Zero)) sent=true;
        }
        return sent ? 0 : 42;
    }

    static readonly string Installed=Path.Combine(Environment.GetFolderPath(
        Environment.SpecialFolder.ProgramFiles),"SkydiveCallKR");
    static int OnDemand() {
        string[] allowed=File.ReadAllLines(Path.Combine(Installed,"host.txt"));
        if(allowed.Length!=3 || allowed[0]!=WindowsIdentity.GetCurrent().User.Value) return 61;
        int session=Process.GetCurrentProcess().SessionId;
        foreach(var candidate in Process.GetProcessesByName("SkydiveCall")) {
            using(candidate) {
                try {
                    if(candidate.SessionId!=session || !String.Equals(candidate.MainModule.FileName,
                          allowed[1],StringComparison.OrdinalIgnoreCase)) continue;
                    using(var sha=System.Security.Cryptography.SHA256.Create())
                    using(var f=File.OpenRead(allowed[1])) {
                        if(BitConverter.ToString(sha.ComputeHash(f)).Replace("-","")!=allowed[2]) return 61;
                    }
                    if(candidate.HasExited) continue;
                    return Bridge("SkydiveCall_"+candidate.Id.ToString("x32"),candidate.Id,allowed[1]);
                } catch(System.ComponentModel.Win32Exception) { continue; }
            }
        }
        return 61;
    }

    static int Bridge(string pipeName, int host,string installedHost=null) {
        if (!System.Text.RegularExpressions.Regex.IsMatch(pipeName, @"^SkydiveCall_[a-f0-9]{32}$")) return 60;
        using(var pipe=new NamedPipeClientStream(".",pipeName,PipeDirection.InOut,
                  PipeOptions.None,TokenImpersonationLevel.Identification)) {
            pipe.Connect(10000);
            uint actual;
            if(!GetNamedPipeServerProcessId(pipe.SafePipeHandle.DangerousGetHandle(),out actual) ||
               actual!=host) return 61;
            int session=Process.GetCurrentProcess().SessionId;
            string directory=Path.GetDirectoryName(typeof(VoiceButton).Assembly.Location);
            string exe=installedHost??Path.GetFullPath(Path.Combine(directory,@"..\SkydiveCall.exe"));
            using(var parent=Process.GetProcessById(host)) {
                if(parent.SessionId!=session || !String.Equals(parent.MainModule.FileName,exe,
                    StringComparison.OrdinalIgnoreCase)) return 61;
            }
            var principal=new WindowsPrincipal(WindowsIdentity.GetCurrent());
            pipe.WriteByte((byte)(principal.IsInRole(WindowsBuiltInRole.Administrator)?1:0));
            int selected=0;
            double created=0;
            int idlePid=0;
            double idleBorn=0;
            Stopwatch closing=null;
            // No generic input, file, program, or command execution.
            while(true) {
                int op=pipe.ReadByte();
                if(op<1) return 0;
                if(op<1 || op>6) return 62;
                byte[] data=new byte[12];
                for(int pos=0;pos<data.Length;) {
                    int n=pipe.Read(data,pos,data.Length-pos);
                    if(n<=0) return 0;
                    pos+=n;
                }
                int pid=BitConverter.ToInt32(data,0);
                double born=BitConverter.ToDouble(data,4);
                int code=30;
                try {
                    using(var target=Process.GetProcessById(pid)) {
                        if(target.SessionId==session && IsTarget(target,born)) {
                            if(op==5 && ((selected==pid && created==born) || (idlePid==pid && idleBorn==born))) {
                                closing=null;
                                code=ParkComposer(target,born,pipe);
                                if(code==0) {idlePid=pid; idleBorn=born;}
                            } else if(op==6) {
                                code=ValidateIdle(target,born,pipe);
                                if(code==0) {idlePid=pid; idleBorn=born; selected=0; closing=null;}
                            } else if(op==1) {
                                bool warm=idlePid==pid && idleBorn==born;
                                selected=0; closing=null;
                                code=StartVoice(target,born,delegate {return Connected(pipe);},false,warm);
                                if(code==0 || (warm && code==10)) { selected=pid; created=born; idlePid=0; }
                            } else if((selected==pid && created==born) || ((op==2 || op==4) && idlePid==pid && idleBorn==born)) {
                                if(op==2) {
                                    code=CloseOwned(target,born,pipe);
                                    closing=(code==0)?Stopwatch.StartNew():null;
                                } else if(op==3 && closing!=null && closing.ElapsedMilliseconds>=1800
                                        && closing.ElapsedMilliseconds<8000) {
                                    closing=null;
                                    code=EndRemaining(target,born,pipe);
                                } else if(op==4) code=QuitMenu(target,born,pipe);
                            }
                        }
                    }
                } catch(UnauthorizedAccessException) {code=31;}
                  catch(Exception) {code=32;}
                pipe.WriteByte((byte)code);
            }
        }
    }

    static int StartVoice(Process p,double born,Func<bool> ok,bool probe=false,bool requireEmpty=false) {
        var clock=Stopwatch.StartNew();
        int last=20;
        do {
            if (!IsTarget(p,born) || !ok()) return 30;
            if (Recording()) return 10;
            last=Scan(p.Id,delegate {return IsTarget(p,born) && !Recording() && ok();},probe,requireEmpty);
            if (last!=20 && last!=21 && last!=23 && !(probe && last==43)) return last;
            Thread.Sleep(45);
        } while(clock.ElapsedMilliseconds<2400);
        return last;
    }
    [MTAThread]
    public static int Main(string[] args) {
        try {
            if(args.Length==1 && args[0]=="--check") return
                SingleComposer(new IntPtr[0])==IntPtr.Zero &&
                SingleComposer(new[]{new IntPtr(4),new IntPtr(5)})==IntPtr.Zero &&
                SingleComposer(new[]{new IntPtr(4),new IntPtr(4)})==new IntPtr(4) &&
                IsStart("Mic","Speak to Skydive, Share your screen","") &&
                IsStart("","스카이다이브에 말하기","") &&
                !IsStart("Allow","Allow","Allow microphone access to speak to Skydive") &&
                !IsStart("Mic","Share your screen","") && !IsStart("Mic","","") &&
                !IsStart("Allow","Speak to Skydive","") &&
                !IsStart("Mic","Mute microphone","Speak to Skydive") &&
                !IsStart("Mic","Continue","") && !IsStart("Stop","Stop Skydive","") ? 0 : 40;
            if(String.Equals(Path.GetDirectoryName(typeof(VoiceButton).Assembly.Location),Installed,
                       StringComparison.OrdinalIgnoreCase))
                return args.Length==1 && args[0]=="--on-demand" ? OnDemand() : 30;
            int id;
            if(args.Length==3 && args[0]=="--bridge" && Int32.TryParse(args[2],out id)) return Bridge(args[1],id);
            return 30;
        } catch(UnauthorizedAccessException) {return 31;}
          catch(Exception) {return 32;}
    }
}
