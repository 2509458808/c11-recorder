package cn.personal.c11recorder;
import android.content.*;
import android.os.*;
import android.provider.Settings;
import android.view.*;
import java.io.*;
import java.lang.Process;
import java.util.*;
import java.util.regex.*;
/** C11 signals are read from C11CarXml / C11CarSomeIp log events, as in the reference. */
public final class BlindController {
 private final Context context;private final CaptureSession.Consumer sink;private final Handler ui=new Handler(Looper.getMainLooper());private volatile boolean closed;private volatile Process process;
 private PreviewView overlay;private int active=-1;private long left,right,hazard;private final WindowManager manager;
 public BlindController(Context c,CaptureSession.Consumer s){context=c;sink=s;manager=(WindowManager)c.getSystemService(Context.WINDOW_SERVICE);}
 public void start(){new Thread(()->{
  Pattern xml=Pattern.compile("C11CarXml.*?node_name\\s*:\\s*([A-Za-z0-9_]+)\\s+setTextContent\\s*:\\s*([^\\s<]+)");
  Pattern ip=Pattern.compile("C11CarSomeIp.*?eventId\\s*:\\s*(\\d{3,6})\\s+value\\s*:\\s*(-?\\d+(?:\\.\\d+)?)");
  try{process=new ProcessBuilder("/system/bin/logcat","-v","brief","-T","1","-b","main","-b","system","C11CarXml:V","C11CarSomeIp:V","*:S").redirectErrorStream(true).start();
   try(BufferedReader input=new BufferedReader(new InputStreamReader(process.getInputStream()))){String line;while(!closed&&(line=input.readLine())!=null){
    Matcher m=xml.matcher(line);String key=null,value=null;if(m.find()){key=m.group(1).toLowerCase(Locale.ROOT);value=m.group(2);}else{m=ip.matcher(line);if(m.find()){key=m.group(1).equals("9106")?"cmslturnlight":m.group(1).equals("9107")?"cmsrturnlight":null;value=m.group(2);}}
    if(key!=null&&value!=null){boolean on=!Arrays.asList("0","0.0","false","off","none","closed").contains(value.toLowerCase(Locale.ROOT));long now=SystemClock.elapsedRealtime();
     if(key.equals("cmslturnlight")&&on)left=now;if(key.equals("cmsrturnlight")&&on)right=now;if((key.equals("cmshazardlight")||key.equals("cmsdoubleflash"))&&on)hazard=now;
    }
    if(line.toLowerCase(Locale.ROOT).contains("permission denied"))sink.status("补盲需要 ADB 授予 READ_LOGS 权限");
   }}
  }catch(IOException e){sink.status("车辆信号读取失败: "+e.getMessage());}
 },"c11-signals").start();
  ui.post(new Runnable(){public void run(){if(closed)return;long now=SystemClock.elapsedRealtime();boolean l=now-left<1200,r=now-right<1200;int wanted=hazard>0&&now-hazard<1500||l&&r?-1:l?2:r?3:-1;
   if(!context.getSharedPreferences("settings",0).getBoolean("blind",false))wanted=-1;
   if(wanted!=active){if(overlay!=null){manager.removeView(overlay);overlay=null;}active=-1;
    if(wanted>=0){if(Settings.canDrawOverlays(context)){try{overlay=new PreviewView(context,wanted);WindowManager.LayoutParams p=new WindowManager.LayoutParams(560,420,WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,android.graphics.PixelFormat.TRANSLUCENT);p.gravity=Gravity.TOP|(wanted==2?Gravity.LEFT:Gravity.RIGHT);p.y=80;manager.addView(overlay,p);active=wanted;}catch(RuntimeException e){sink.status("补盲悬浮窗失败: "+e.getMessage());overlay=null;}}else sink.status("补盲需要显示在其他应用上层权限");}
   }ui.postDelayed(this,100);
  }});
 }
 public void close(){closed=true;Process p=process;if(p!=null)p.destroy();ui.post(()->{if(overlay!=null){manager.removeView(overlay);overlay=null;}});}
}
