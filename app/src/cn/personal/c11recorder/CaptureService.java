package cn.personal.c11recorder;
import android.app.*;
import android.content.*;
import android.graphics.*;
import android.os.*;
import android.widget.Toast;
import com.kaka.recorder.capture.Yuv;
import java.io.*;
import java.util.concurrent.atomic.*;
public final class CaptureService extends Service implements CaptureSession.Consumer {
 public static volatile CaptureService current;public final Object imageLock=new Object();public final Bitmap[] images=new Bitmap[4];
 private final long[] previews=new long[4];private final int[][] argb=new int[4][];private final Recorder[] recorders=new Recorder[4];private CaptureSession session;private RemoteClient remote;private SentryMonitor sentry;private BlindController blind;
 private PowerManager.WakeLock wake;private final AtomicBoolean lock=new AtomicBoolean(),retryRecording=new AtomicBoolean();private final StringBuilder logs=new StringBuilder();private volatile boolean recording,recordingSuspended;private volatile long lastFrameAt;private boolean ending;
 public void onCreate(){super.onCreate();current=this;NotificationManager n=(NotificationManager)getSystemService(NOTIFICATION_SERVICE);n.createNotificationChannel(new NotificationChannel("capture","车机记录",NotificationManager.IMPORTANCE_LOW));
  PendingIntent open=PendingIntent.getActivity(this,0,new Intent(this,MainActivity.class),PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE);
  startForeground(1,new Notification.Builder(this,"capture").setContentTitle("C11 私人记录仪").setContentText("真实摄像头采集服务").setSmallIcon(android.R.drawable.presence_video_online).setContentIntent(open).build());
  wake=((PowerManager)getSystemService(POWER_SERVICE)).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,"c11:capture");wake.acquire();
  remote=new RemoteClient(this,this);sentry=new SentryMonitor(this,this,()->lock.set(true));blind=new BlindController(this,this);blind.start();session=new CaptureSession(this,this);
 }
 public int onStartCommand(Intent intent,int flags,int startId){
  if(ending)return START_NOT_STICKY;SharedPreferences p=getSharedPreferences("settings",0);recording=p.getBoolean("record",false);
  String action=intent==null?null:intent.getAction();if("STOP".equals(action)){ending=true;session.stop();new Thread(()->{try{session.awaitStop();}catch(InterruptedException e){Thread.currentThread().interrupt();}stopSelf();},"capture-stop").start();return START_NOT_STICKY;}
  if("RETRY_RECORDING".equals(action))retryRecording.set(true);
  int[] ids=new int[4];int[] defaults={2,1,0,3};for(int i=0;i<4;i++)ids[i]=p.getInt("ch"+i,defaults[i]);session.start(ids,p.getInt("fps",20));return START_STICKY;
 }
 public void frame(int ch,byte[] data,int w,int h,long time){
  lastFrameAt=SystemClock.elapsedRealtime();
  if(retryRecording.getAndSet(false)){for(int i=0;i<4;i++)if(recorders[i]!=null){recorders[i].close();recorders[i]=null;}recordingSuspended=false;}
  SharedPreferences p=getSharedPreferences("settings",0);recording=p.getBoolean("record",false);boolean wanted=(recording||p.getBoolean("sentry",false))&&!recordingSuspended;
  if(wanted){if(recorders[ch]==null)recorders[ch]=new Recorder(this,ch,this);recorders[ch].frame(data,w,h,time,p.getInt("fps",20),p.getInt("segment",60));}else if(recorders[ch]!=null){recorders[ch].close();recorders[ch]=null;}
  if(lock.getAndSet(false))for(Recorder recorder:recorders)if(recorder!=null)recorder.lock();
  if(time-previews[ch]>=120000){previews[ch]=time;if(argb[ch]==null)argb[ch]=new int[640*480];Yuv.uyvyToArgbScaled(data,argb[ch],w,h,640,480,0);synchronized(imageLock){if(images[ch]==null)images[ch]=Bitmap.createBitmap(640,480,Bitmap.Config.ARGB_8888);images[ch].setPixels(argb[ch],0,640,0,0,640,480);}}
  remote.frame(ch,data,w,h,time);sentry.frame(ch,data,w,h,time);
 }
 public void status(String message){android.util.Log.i("C11Personal",message);synchronized(logs){logs.append(new java.text.SimpleDateFormat("HH:mm:ss",java.util.Locale.US).format(new java.util.Date())).append(' ').append(message).append('\n');if(logs.length()>24000)logs.delete(0,logs.length()-18000);}}
 public String log(){synchronized(logs){return logs.toString();}}
 public void recordingFailed(String message){boolean notify=!recordingSuspended;recordingSuspended=true;status(message);if(notify)new Handler(getMainLooper()).post(()->Toast.makeText(this,message+"；预览和远程看车继续，恢复 U 盘后到设置重试",Toast.LENGTH_LONG).show());}
 public String recordingStatus(){if(recordingSuspended)return "U 盘录像暂停";SharedPreferences p=getSharedPreferences("settings",0);return p.getBoolean("record",false)||p.getBoolean("sentry",false)?"U 盘录像已启用":"录像关闭";}
 public void stopped(){for(int i=0;i<4;i++)if(recorders[i]!=null){recorders[i].close();recorders[i]=null;}synchronized(imageLock){for(int i=0;i<4;i++){if(images[i]!=null)images[i].recycle();images[i]=null;}}}
 public boolean isCapturing(){return session!=null&&session.isRunning();}
 public boolean isReceiving(){return isCapturing()&&lastFrameAt>0&&SystemClock.elapsedRealtime()-lastFrameAt<5000;}
 public void lockClips(){lock.set(true);}
 public void snapshots(){new Thread(()->{try{android.net.Uri tree=UsbStorage.requireTree(this);android.net.Uri parent=android.provider.DocumentsContract.buildDocumentUriUsingTree(tree,android.provider.DocumentsContract.getTreeDocumentId(tree));synchronized(imageLock){for(int i=0;i<4;i++)if(images[i]!=null){android.net.Uri target=android.provider.DocumentsContract.createDocument(getContentResolver(),parent,"image/jpeg","c11_"+System.currentTimeMillis()+"_ch"+i+".jpg");if(target==null)throw new IOException("U 盘无法创建照片");try(OutputStream out=getContentResolver().openOutputStream(target,"wt")){if(out==null||!images[i].compress(Bitmap.CompressFormat.JPEG,90,out))throw new IOException("U 盘照片写入失败");}}}status("四路照片已直接保存到 U 盘");new Handler(getMainLooper()).post(()->Toast.makeText(this,"照片已保存到 U 盘",Toast.LENGTH_SHORT).show());}catch(Exception e){status("U 盘拍照失败: "+e.getMessage());new Handler(getMainLooper()).post(()->Toast.makeText(this,"U 盘拍照失败："+e.getMessage(),Toast.LENGTH_LONG).show());}},"snapshot").start();}
 public IBinder onBind(Intent i){return null;}
 public void onDestroy(){ending=true;if(session!=null)session.stop();if(blind!=null)blind.close();if(remote!=null)remote.close();if(sentry!=null)sentry.close();new Thread(()->{try{if(session!=null)session.awaitStop();}catch(InterruptedException e){Thread.currentThread().interrupt();}if(wake!=null&&wake.isHeld())wake.release();},"capture-cleanup").start();if(current==this)current=null;super.onDestroy();}
}
