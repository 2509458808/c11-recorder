package cn.personal.c11recorder;
import android.content.*;
import android.os.*;
import com.kaka.recorder.capture.ZeroCopyIo;
import java.io.*;
import java.lang.Process;
import java.nio.*;
import java.util.*;
import java.util.concurrent.*;
public final class CaptureSession {
 private static final java.util.concurrent.atomic.AtomicReference<CaptureSession> OWNER=new java.util.concurrent.atomic.AtomicReference<>();
 public interface Consumer {void frame(int channel,byte[] uyvy,int w,int h,long time);void status(String message);default void stopped(){}default void recordingFailed(String message){status(message);}}
 private final Context context;private final Consumer consumer;private volatile boolean stopping;
 private Thread worker;private volatile Process process;
 public CaptureSession(Context c,Consumer sink){context=c.getApplicationContext();consumer=sink;}
 public synchronized void start(int[] ids,int fps){
  if(worker!=null&&worker.isAlive())return;
  if(process!=null&&process.isAlive()){consumer.status("旧采集进程仍在运行，拒绝重复启动；请重启车机后再试");return;}
  CaptureSession previous=OWNER.get();if(previous!=null&&(previous.worker==null||!previous.worker.isAlive())&&(previous.process==null||!previous.process.isAlive()))OWNER.compareAndSet(previous,null);
  if(!OWNER.compareAndSet(null,this)){consumer.status("上次采集尚未完全释放，拒绝同时启动第二个采集会话");return;}
  stopping=false;worker=new Thread(()->{
   ZeroCopyIo io=null;int socket=-1;ArrayList<Integer> descriptors=new ArrayList<>();ArrayList<long[]> maps=new ArrayList<>();
   try{
    File bin=new File(context.getFilesDir(),"bin");if(!bin.isDirectory()&&!bin.mkdirs())throw new IOException("Cannot create bin directory");
    for(String name:new String[]{"xp_capture","cam_probe","libais_client.so","libmmosal_proprietary.so","libuhab.so"}){
     File file=new File(bin,name);if(!file.exists()){
      File temp=new File(bin,name+".tmp");try(InputStream in=context.getAssets().open("bin/"+name);OutputStream out=new FileOutputStream(temp)){byte[] buf=new byte[8192];int n;while((n=in.read(buf))>=0)out.write(buf,0,n);}
      if(!temp.renameTo(file))throw new IOException("Cannot extract "+name);
     }
     if(!file.setReadable(true,true))throw new IOException("Cannot read "+name);
     if(!name.endsWith(".so")&&!file.setExecutable(true,true))throw new IOException("Cannot execute "+name);
    }
    String cams=ids[0]+","+ids[1]+","+ids[2]+","+ids[3];String name="@personal_c11_"+android.os.Process.myPid();
    ProcessBuilder pb=new ProcessBuilder(new File(bin,"xp_capture").getPath(),"--cams",cams,"--socket",name,"--fps",String.valueOf(fps),"--time","86400");
    pb.directory(bin);pb.redirectErrorStream(true);pb.environment().put("LD_LIBRARY_PATH",bin+":/system/lib64:/vendor/lib64:/system/lib");pb.environment().put("TMPDIR",context.getCacheDir().getPath());
    if(stopping)return;process=pb.start();final Process capture=process;
    Thread logs=new Thread(()->{try(BufferedReader r=new BufferedReader(new InputStreamReader(capture.getInputStream()))){String s;while((s=r.readLine())!=null)consumer.status("采集: "+s);}catch(IOException ignored){}},"capture-log");logs.setDaemon(true);logs.start();
    io=ZeroCopyIo.INSTANCE;long deadline=SystemClock.elapsedRealtime()+12000;
    while(!stopping&&SystemClock.elapsedRealtime()<deadline){socket=io.nativeConnect(name);if(socket>=0)break;if(!capture.isAlive())throw new IOException("采集程序退出，请查看诊断日志");Thread.sleep(100);}
    if(stopping)return;if(socket<0)throw new IOException("Socket 连接失败 errno="+(-socket));
    io.nativeSetRecvTimeout(socket,500);byte[] packet=new byte[8192];int[] incoming=new int[128];int n=0;
    deadline=SystemClock.elapsedRealtime()+8000;
    while(!stopping&&SystemClock.elapsedRealtime()<deadline){Arrays.fill(incoming,-1);n=io.nativeRecvMsg(socket,packet,incoming);for(int fd:incoming)if(fd>=0)descriptors.add(fd);if(n>0)break;if(n==0||n<0&&n!=-11)throw new IOException("Handshake errno="+(-n));}
    if(stopping)return;MacfProtocol.Channel[] channels=MacfProtocol.handshake(packet,n,descriptors.size());
    long[] addresses=new long[descriptors.size()];
    for(int i=0;i<addresses.length;i++){long[] size=new long[1];long addr=io.nativeMapProbe(descriptors.get(i),size);if(addr<=0)throw new IOException("mmap errno="+(-addr));maps.add(new long[]{addr,size[0]});addresses[i]=addr;}
    byte[][] pixels=new byte[4][];int[] order=new int[4];
    for(int i=0;i<4;i++){
     MacfProtocol.Channel c=channels[i];order[i]=-1;for(int j=0;j<4;j++)if(ids[j]==c.id)order[i]=j;
     if(order[i]<0)throw new IOException("Handshake channel not configured: "+c.id);
     for(int j=c.offset;j<c.offset+c.buffers;j++)if(maps.get(j)[1]<(long)c.stride*959+2560)throw new IOException("映射尺寸不足");
     pixels[i]=new byte[1280*960*2];consumer.status("通道 "+order[i]+" → ID "+c.id+" / "+c.width+"×"+c.height+" / stride "+c.stride);
    }
    io.nativeSetRcvBuf(socket,1048576);byte[] pending=new byte[8228];int fill=0;long last=SystemClock.elapsedRealtime();
    while(!stopping){
     Arrays.fill(incoming,-1);n=io.nativeRecvMsg(socket,packet,incoming);for(int fd:incoming)if(fd>=0)io.nativeCloseFd(fd);
     if(n==-11){if(SystemClock.elapsedRealtime()-last>10000)throw new IOException("10 秒未收到画面");continue;}
     if(n<=0)throw new IOException("采集断开 errno="+(-n));last=SystemClock.elapsedRealtime();
     if(fill+n>pending.length)throw new IOException("Frame stream overflow");System.arraycopy(packet,0,pending,fill,n);fill+=n;int offset=0;
     while(offset+36<=fill){
      int index=MacfProtocol.frame(pending,offset,fill-offset,channels);int id=ByteBuffer.wrap(pending).order(ByteOrder.LITTLE_ENDIAN).getInt(offset+8);
      for(int i=0;i<4;i++)if(channels[i].id==id){int result=io.nativeCopyRect(addresses[index],channels[i].stride,0,960,2560,pixels[i]);if(result<0)throw new IOException("Frame copy errno="+(-result));consumer.frame(order[i],pixels[i],1280,960,SystemClock.elapsedRealtimeNanos()/1000);break;}
      offset+=36;
     }
     if(offset>0){System.arraycopy(pending,offset,pending,0,fill-offset);fill-=offset;}
    }
   }catch(Throwable e){consumer.status("取流失败: "+e.getClass().getSimpleName()+" "+e.getMessage());}
   finally{
    // Only this thread reads/unmaps; stop() never closes a descriptor while JNI is reading it.
    if(io!=null){for(long[] map:maps)try{io.nativeUnmap(map[0],map[1]);}catch(Throwable ignored){}for(int fd:descriptors)try{io.nativeCloseFd(fd);}catch(Throwable ignored){}if(socket>=0)try{io.nativeCloseFd(socket);}catch(Throwable ignored){}}
    Process p=process;if(p!=null){p.destroy();try{if(!p.waitFor(4,TimeUnit.SECONDS))consumer.status("采集程序未释放；请重启车机后再试，未强制杀死驱动句柄");}catch(InterruptedException e){Thread.currentThread().interrupt();}}
    consumer.stopped();if(process==null||!process.isAlive())OWNER.compareAndSet(this,null);consumer.status("取流已停止");
   }
  },"c11-capture");worker.start();
 }
 public void stop(){stopping=true;}
 public boolean isRunning(){Thread t=worker;return t!=null&&t.isAlive()&&!stopping;}
 public void awaitStop()throws InterruptedException{Thread t=worker;if(t!=null&&t!=Thread.currentThread())t.join();}
}
