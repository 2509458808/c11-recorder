package cn.personal.c11recorder;
import android.content.*;
import android.graphics.*;
import com.kaka.recorder.capture.Yuv;
import java.io.*;
import java.net.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.*;
import android.os.SystemClock;
import org.json.JSONObject;
public final class RemoteClient {
 private final Context context;private final CaptureSession.Consumer sink;
 private final ExecutorService worker=Executors.newFixedThreadPool(4);private final ScheduledExecutorService control=Executors.newSingleThreadScheduledExecutor();private final AtomicBoolean[] busy={new AtomicBoolean(),new AtomicBoolean(),new AtomicBoolean(),new AtomicBoolean()};private final long[] last=new long[4];private volatile boolean closed;
 private final ExecutorService transport=Executors.newSingleThreadExecutor();private final byte[][] pending=new byte[4][];private volatile Socket uploadSocket;private volatile long writingSince;private final ScheduledExecutorService watchdog=Executors.newSingleThreadScheduledExecutor();
 private volatile int demandFps=1,demandMask=15;private volatile long demandUntil;private volatile String demandEndpoint="",demandCredentials="";private long nextPoll,errorAt;
 public RemoteClient(Context c,CaptureSession.Consumer s){context=c;sink=s;
  watchdog.scheduleWithFixedDelay(()->{Socket socket=uploadSocket;if(socket==null)return;SharedPreferences p=context.getSharedPreferences("settings",0);long now=SystemClock.elapsedRealtime();if(closed||now>=demandUntil||!p.getBoolean("remote",false)||!demandEndpoint.equals(p.getString("server",""))||!demandCredentials.equals(android.util.Base64.encodeToString((p.getString("remote_account","")+":"+p.getString("remote_password","")).getBytes(java.nio.charset.StandardCharsets.UTF_8),android.util.Base64.NO_WRAP))||(writingSince>0&&now-writingSince>5000))try{socket.close();}catch(IOException ignored){}},0,100,TimeUnit.MILLISECONDS);
  control.scheduleWithFixedDelay(()->{
   SharedPreferences p=context.getSharedPreferences("settings",0);String endpoint=p.getString("server","");String token=android.util.Base64.encodeToString((p.getString("remote_account","")+":"+p.getString("remote_password","")).getBytes(java.nio.charset.StandardCharsets.UTF_8),android.util.Base64.NO_WRAP);long now=SystemClock.elapsedRealtime();
   if(closed||!p.getBoolean("remote",false)||endpoint.isEmpty()||!p.getString("remote_account","").matches("[A-Za-z0-9_.-]{1,64}")||p.getString("remote_password","").codePointCount(0,p.getString("remote_password","").length())<8){demandUntil=0;nextPoll=0;return;}
   if(now<nextPoll&&endpoint.equals(demandEndpoint)&&token.equals(demandCredentials))return;
   HttpURLConnection conn=null;
   try{
    URL url=new URL(endpoint.replaceAll("/+$","")+"/api/demand");if((!"https".equals(url.getProtocol())&&!"http".equals(url.getProtocol()))||url.getUserInfo()!=null)throw new IOException("远程地址必须使用 HTTP 或 HTTPS");
    conn=(HttpURLConnection)url.openConnection();conn.setConnectTimeout(5000);conn.setReadTimeout(5000);conn.setInstanceFollowRedirects(false);conn.setRequestProperty("Authorization","Basic "+token);conn.setRequestProperty("Cache-Control","no-cache");
    int status=conn.getResponseCode();if(status!=200)throw new IOException("观看状态 HTTP "+status+"，请确认服务端已更新");
    ByteArrayOutputStream data=new ByteArrayOutputStream();try(InputStream input=conn.getInputStream()){byte[] buffer=new byte[1024];int n;while((n=input.read(buffer))!=-1){if(data.size()+n>4096)throw new IOException("观看状态响应过大");data.write(buffer,0,n);}}
    JSONObject response=new JSONObject(data.toString("UTF-8"));boolean wanted=response.getBoolean("upload");int fps=response.getInt("fps");if(wanted&&fps!=1&&fps!=3&&fps!=5&&fps!=10&&fps!=15&&fps!=20)throw new IOException("Invalid demand FPS");org.json.JSONArray channels=response.optJSONArray("channels");int mask=channels==null?15:0;for(int i=0;channels!=null&&i<channels.length();i++){int ch=channels.getInt(i);if(ch<0||ch>3)throw new IOException("Invalid channel demand");mask|=1<<ch;}int lease=response.getInt("validForSeconds");if(lease<1||lease>5)throw new IOException("观看状态有效期错误");
    SharedPreferences current=context.getSharedPreferences("settings",0);if(closed||!current.getBoolean("remote",false)||!endpoint.equals(current.getString("server",""))||!token.equals(android.util.Base64.encodeToString((current.getString("remote_account","")+":"+current.getString("remote_password","")).getBytes(java.nio.charset.StandardCharsets.UTF_8),android.util.Base64.NO_WRAP))){demandUntil=0;return;}
    demandMask=mask;demandFps=Math.max(1,fps);demandEndpoint=endpoint;demandCredentials=token;long received=SystemClock.elapsedRealtime();demandUntil=wanted?received+lease*1000L:0;if(!wanted){Socket socket=uploadSocket;if(socket!=null)try{socket.close();}catch(IOException ignored){}}nextPoll=received+(wanted?1000:10000);
   }catch(Exception e){demandUntil=0;Socket socket=uploadSocket;if(socket!=null)try{socket.close();}catch(IOException ignored){}nextPoll=SystemClock.elapsedRealtime()+10000;demandEndpoint=endpoint;demandCredentials=token;if(SystemClock.elapsedRealtime()-errorAt>30000){errorAt=SystemClock.elapsedRealtime();sink.status("按需上传已暂停: "+e.getClass().getSimpleName()+" "+e.getMessage());}}
   finally{if(conn!=null)conn.disconnect();}
  },0,1,TimeUnit.SECONDS);
  transport.execute(()->{
   Socket socket=null;OutputStream output=null;String connectedEndpoint="",connectedCredentials="";int channel=0;
   try{
    while(!closed){
     SharedPreferences p=context.getSharedPreferences("settings",0);String endpoint=p.getString("server",""),token=android.util.Base64.encodeToString((p.getString("remote_account","")+":"+p.getString("remote_password","")).getBytes(java.nio.charset.StandardCharsets.UTF_8),android.util.Base64.NO_WRAP);
     boolean allowed=p.getBoolean("remote",false)&&SystemClock.elapsedRealtime()<demandUntil&&endpoint.equals(demandEndpoint)&&token.equals(demandCredentials);
     if(!allowed||!endpoint.equals(connectedEndpoint)||!token.equals(connectedCredentials)){
      if(socket!=null){try{socket.close();}catch(IOException ignored){}socket=null;uploadSocket=null;output=null;}
      if(!allowed){synchronized(pending){for(int i=0;i<4;i++)pending[i]=null;}Thread.sleep(20);continue;}
     }
     byte[] jpeg=null;int selected=-1;
     synchronized(pending){for(int i=0;i<4;i++){int candidate=(channel+i)%4;if((demandMask&(1<<candidate))==0){pending[candidate]=null;continue;}if(pending[candidate]!=null){selected=candidate;jpeg=pending[candidate];pending[candidate]=null;channel=(candidate+1)%4;break;}}}
     if(jpeg==null){Thread.sleep(5);continue;}
     try{
      if(socket==null){
       URL url=new URL(endpoint.replaceAll("/+$","")+"/api/publish");if(token.length()>1024)throw new IOException("Invalid account credentials");
       socket="https".equals(url.getProtocol())?javax.net.ssl.SSLSocketFactory.getDefault().createSocket():new Socket();uploadSocket=socket;
       socket.connect(new InetSocketAddress(url.getHost(),url.getPort()>0?url.getPort():url.getDefaultPort()),5000);socket.setSoTimeout(5000);socket.setTcpNoDelay(true);
       if(socket instanceof javax.net.ssl.SSLSocket){javax.net.ssl.SSLParameters parameters=((javax.net.ssl.SSLSocket)socket).getSSLParameters();parameters.setEndpointIdentificationAlgorithm("HTTPS");((javax.net.ssl.SSLSocket)socket).setSSLParameters(parameters);((javax.net.ssl.SSLSocket)socket).startHandshake();}
       output=socket.getOutputStream();String headers="POST "+url.getFile()+" HTTP/1.1\r\nHost: "+url.getAuthority()+"\r\nAuthorization: Basic "+token+"\r\nContent-Type: application/x-c11-jpeg-stream\r\nTransfer-Encoding: chunked\r\nExpect: 100-continue\r\nConnection: close\r\n\r\n";writingSince=SystemClock.elapsedRealtime();output.write(headers.getBytes("US-ASCII"));output.flush();writingSince=0;
       ByteArrayOutputStream handshake=new ByteArrayOutputStream();InputStream input=socket.getInputStream();int value;String response="";
       while(handshake.size()<4096&&(value=input.read())!=-1){handshake.write(value);if(value==10){response=handshake.toString("US-ASCII");if(response.endsWith("\r\n\r\n"))break;}}
       if(!response.startsWith("HTTP/1.0 100 ")&&!response.startsWith("HTTP/1.1 100 "))throw new IOException("Upload stream handshake failed; upgrade server");
       connectedEndpoint=endpoint;connectedCredentials=token;
      }
      if(closed||SystemClock.elapsedRealtime()>=demandUntil||(demandMask&(1<<selected))==0)continue;
      writingSince=SystemClock.elapsedRealtime();output.write((Integer.toHexString(jpeg.length+5)+"\r\n").getBytes("US-ASCII"));int packetSize=jpeg.length+1;output.write(new byte[]{(byte)(packetSize>>>24),(byte)(packetSize>>>16),(byte)(packetSize>>>8),(byte)packetSize});output.write(selected);output.write(jpeg);output.write(new byte[]{13,10});output.flush();writingSince=0;
     }catch(Exception e){writingSince=0;if(socket!=null)try{socket.close();}catch(IOException ignored){}socket=null;uploadSocket=null;output=null;demandUntil=0;sink.status("Continuous upload paused: "+e.getMessage());}
    }
   }catch(InterruptedException ignored){Thread.currentThread().interrupt();}
   finally{if(socket!=null)try{socket.close();}catch(IOException ignored){}uploadSocket=null;}
  });
 }
 public synchronized void frame(int ch,byte[] data,int w,int h,long now){
  SharedPreferences p=context.getSharedPreferences("settings",0);String endpoint=p.getString("server","");String token=android.util.Base64.encodeToString((p.getString("remote_account","")+":"+p.getString("remote_password","")).getBytes(java.nio.charset.StandardCharsets.UTF_8),android.util.Base64.NO_WRAP);
  if(closed||SystemClock.elapsedRealtime()>=demandUntil||!endpoint.equals(demandEndpoint)||!token.equals(demandCredentials)||ch<0||ch>=4||(demandMask&(1<<ch))==0||!p.getBoolean("remote",false)||endpoint.isEmpty()||!p.getString("remote_account","").matches("[A-Za-z0-9_.-]{1,64}")||p.getString("remote_password","").codePointCount(0,p.getString("remote_password","").length())<8||now<last[ch]||!busy[ch].compareAndSet(false,true))return;
  long interval=1000000L/demandFps;last[ch]=Math.max(now-interval,last[ch])+interval;byte[] copy=data.clone();
  worker.execute(()->{Bitmap bitmap=null;try{
   if(closed||SystemClock.elapsedRealtime()>=demandUntil||(demandMask&(1<<ch))==0)return;
   URL url=new URL(endpoint.replaceAll("/+$","")+"/api/frame/"+ch);if((!"https".equals(url.getProtocol())&&!"http".equals(url.getProtocol()))||url.getUserInfo()!=null)throw new IOException("远程地址必须使用 HTTP 或 HTTPS");
   int[] pixels=new int[640*480];Yuv.uyvyToArgbScaled(copy,pixels,w,h,640,480,0);bitmap=Bitmap.createBitmap(pixels,640,480,Bitmap.Config.ARGB_8888);ByteArrayOutputStream out=new ByteArrayOutputStream();bitmap.compress(Bitmap.CompressFormat.JPEG,65,out);byte[] jpeg=out.toByteArray();
   SharedPreferences current=context.getSharedPreferences("settings",0);if(closed||SystemClock.elapsedRealtime()>=demandUntil||(demandMask&(1<<ch))==0||!current.getBoolean("remote",false)||!endpoint.equals(current.getString("server",""))||!token.equals(android.util.Base64.encodeToString((current.getString("remote_account","")+":"+current.getString("remote_password","")).getBytes(java.nio.charset.StandardCharsets.UTF_8),android.util.Base64.NO_WRAP)))return;
   synchronized(pending){pending[ch]=jpeg;}
  }catch(Exception e){sink.status("远程上传: "+e.getClass().getSimpleName()+" "+e.getMessage());}finally{if(bitmap!=null)bitmap.recycle();busy[ch].set(false);}});
 }
 public synchronized void close(){closed=true;demandUntil=0;control.shutdownNow();worker.shutdown();transport.shutdownNow();watchdog.shutdownNow();Socket socket=uploadSocket;if(socket!=null)try{socket.close();}catch(IOException ignored){}}
}
