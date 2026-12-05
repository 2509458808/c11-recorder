package cn.personal.c11recorder;
import android.content.*;
import com.kaka.recorder.sentry.NativeDetector;
import java.util.concurrent.*;
import java.util.concurrent.atomic.*;
public final class SentryMonitor {
 private final ExecutorService worker=Executors.newSingleThreadExecutor();private final AtomicBoolean busy=new AtomicBoolean();
 private final Context context;private final CaptureSession.Consumer sink;private final Runnable alert;private final long[] last=new long[4];private long handle,eventTime;private volatile long retryAt;private volatile boolean closed,fatal;private volatile int next;
 public SentryMonitor(Context c,CaptureSession.Consumer s,Runnable event){context=c;sink=s;alert=event;}
 public synchronized void frame(int ch,byte[] data,int w,int h,long now){
  if(closed||fatal||ch!=next||now<retryAt||!context.getSharedPreferences("settings",0).getBoolean("sentry",false)||now-last[ch]<1500000||!busy.compareAndSet(false,true))return;
  last[ch]=now;next=(ch+1)%4;byte[] copy=data.clone();worker.execute(()->{try{
   NativeDetector d=NativeDetector.INSTANCE;if(handle==0){handle=d.nativeInit(context.getAssets(),"models/yolox_s.ncnn.param","models/yolox_s.ncnn.bin");if(handle==0)throw new IllegalStateException(d.nativeLastError());int result=d.nativeSetInputSize(handle,384,256);if(result!=0)throw new IllegalStateException("检测器输入尺寸错误 "+result);sink.status("哨兵模型已加载（原包默认 384×256）");}
   float[] found=d.nativeDetect(handle,copy,w,h,w*2,0.0f,0.45f);if(found==null||found.length%6!=0)throw new IllegalStateException(d.nativeLastError());
   boolean hit=false;for(int i=0;i<found.length;i+=6){boolean valid=true;for(int j=0;j<6;j++)if(!Float.isFinite(found[i+j]))valid=false;if(valid&&found[i+1]>=0.5f&&found[i+2]>=0&&found[i+3]>=0&&found[i+4]>0&&found[i+5]>0&&found[i+3]+found[i+5]>h*0.6f)hit=true;}
   if(hit&&now-eventTime>20000000L){eventTime=now;sink.status("哨兵事件：通道 "+ch+" 检测到近处目标，锁定录像");alert.run();}
  }catch(Throwable e){retryAt=now+10000000;try{fatal=NativeDetector.INSTANCE.nativeOmpBroken();if(handle!=0)NativeDetector.INSTANCE.nativeRelease(handle);}catch(Throwable ignored){}handle=0;sink.status("哨兵推理: "+e.getClass().getSimpleName()+" "+e.getMessage()+(fatal?"；原生推理已停用，请重启应用":"；10 秒后重新初始化"));}finally{busy.set(false);}});
 }
 public synchronized void close(){closed=true;worker.execute(()->{if(handle!=0){NativeDetector.INSTANCE.nativeRelease(handle);handle=0;}});worker.shutdown();}
}
