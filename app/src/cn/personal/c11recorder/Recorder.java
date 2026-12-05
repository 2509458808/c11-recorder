package cn.personal.c11recorder;
import android.media.*;
import android.content.*;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.DocumentsContract;
import android.system.*;
import com.kaka.recorder.capture.Yuv;
import java.io.*;
import java.nio.*;
import java.text.*;
import java.util.*;
/** One hardware encoder per channel; all methods confined to the capture thread. */
public final class Recorder {
 private MediaCodec codec;private MediaMuxer muxer;private int track=-1;private boolean muxing,planar;
 private byte[] nv12,input;private long startUs,lastUs;private Uri document;private ParcelFileDescriptor descriptor;private String grant="",filename;private boolean locked,failed;private final Context context;
 private final int channel;private final CaptureSession.Consumer sink;
 public Recorder(Context context,int id,CaptureSession.Consumer callback){this.context=context;channel=id;sink=callback;}
 public void frame(byte[] uyvy,int w,int h,long time,int fps,int seconds){
  if(failed)return;
  try{
   if(codec!=null&&!grant.equals(context.getSharedPreferences("settings",0).getString("usb",""))){close();if(failed)return;throw new IOException("U 盘授权目录已变更，请重试录像");}
   if(codec!=null&&time-startUs>=seconds*1000000L){close();if(failed)return;}
   if(codec==null){
    Uri tree=UsbStorage.requireTree(context);grant=tree.toString();locked=false;
    filename="c11_"+new SimpleDateFormat("yyyyMMdd_HHmmss_SSS",Locale.US).format(new Date())+"_ch"+channel+"_"+UUID.randomUUID().toString().substring(0,8)+".mp4";
    document=DocumentsContract.createDocument(context.getContentResolver(),DocumentsContract.buildDocumentUriUsingTree(tree,DocumentsContract.getTreeDocumentId(tree)),"application/octet-stream",filename+".partial");
    if(document==null)throw new IOException("无法在 U 盘创建录像");
    descriptor=context.getContentResolver().openFileDescriptor(document,"rw");if(descriptor==null)throw new IOException("无法打开 U 盘录像文件");
    Os.lseek(descriptor.getFileDescriptor(),0,OsConstants.SEEK_SET);
    StructStatVfs space=Os.fstatvfs(descriptor.getFileDescriptor());long available=space.f_bavail*space.f_frsize;
    if(available<1024L*1024*1024){ArrayList<UsbStorage.Clip> clips=UsbStorage.clips(context,tree);Collections.reverse(clips);for(UsbStorage.Clip old:clips){if(available>=1024L*1024*1024)break;if(old.name.contains("_locked"))continue;if(!DocumentsContract.deleteDocument(context.getContentResolver(),old.uri))throw new IOException("无法循环清理 U 盘录像");space=Os.fstatvfs(descriptor.getFileDescriptor());available=space.f_bavail*space.f_frsize;}}
    if(available<256L*1024*1024)throw new IOException("U 盘空间不足，保留锁定录像");
    MediaCodecList list=new MediaCodecList(MediaCodecList.REGULAR_CODECS);Throwable failure=null;
    // Prefer vendor codecs; validate every candidate and fall back if an instance cannot be allocated.
    outer:for(int pass=0;pass<2;pass++)for(MediaCodecInfo info:list.getCodecInfos())if(info.isEncoder()){
     String lower=info.getName().toLowerCase(Locale.ROOT);boolean software=lower.startsWith("omx.google.")||lower.startsWith("c2.android.");if((pass==0)==software)continue;
     for(String type:info.getSupportedTypes())if(type.equalsIgnoreCase("video/avc")){
      MediaCodecInfo.CodecCapabilities caps=info.getCapabilitiesForType(type);if(!caps.getVideoCapabilities().areSizeAndRateSupported(w,h,fps))continue;
      for(int color:new int[]{21,19}){boolean supported=false;for(int f:caps.colorFormats)if(f==color)supported=true;if(!supported)continue;
       MediaCodec candidate=null;try{MediaFormat format=MediaFormat.createVideoFormat("video/avc",w,h);format.setInteger(MediaFormat.KEY_COLOR_FORMAT,color);format.setInteger(MediaFormat.KEY_BIT_RATE,4000000);format.setInteger(MediaFormat.KEY_FRAME_RATE,fps);format.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL,1);candidate=MediaCodec.createByCodecName(info.getName());candidate.configure(format,null,null,MediaCodec.CONFIGURE_FLAG_ENCODE);candidate.start();codec=candidate;planar=color==19;break outer;}catch(Throwable e){failure=e;if(candidate!=null)try{candidate.release();}catch(Throwable ignored){}}
      }
     }
    }
    if(codec==null)throw new IOException("无可用四路编码实例: "+(failure==null?"尺寸或格式不支持":failure.getMessage()));
    muxer=new MediaMuxer(descriptor.getFileDescriptor(),MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4);track=-1;muxing=false;startUs=time;lastUs=0;nv12=new byte[w*h*3/2];input=planar?new byte[nv12.length]:nv12;sink.status("通道 "+channel+" 正在直接写 U 盘");
   }
   int index=codec.dequeueInputBuffer(0);
   if(index>=0){
    Yuv.uyvyToNv12(uyvy,0,nv12,w,h);
    if(planar){int y=w*h;System.arraycopy(nv12,0,input,0,y);for(int i=0;i<y/4;i++){input[y+i]=nv12[y+i*2];input[y+y/4+i]=nv12[y+i*2+1];}}
    ByteBuffer buffer=codec.getInputBuffer(index);if(buffer==null||buffer.capacity()<input.length)throw new IOException("编码器输入尺寸不足");buffer.clear();buffer.put(input);lastUs=Math.max(lastUs+1,time-startUs);codec.queueInputBuffer(index,0,input.length,lastUs,0);
   }
   drain(false);
  }catch(Throwable e){failed=true;close();sink.recordingFailed("通道 "+channel+" U 盘录像已暂停："+e.getMessage());}
 }
 private void drain(boolean eos)throws IOException{
  MediaCodec.BufferInfo info=new MediaCodec.BufferInfo();long deadline=android.os.SystemClock.elapsedRealtime()+3000;
  while(true){int index=codec.dequeueOutputBuffer(info,eos?10000:0);
   if(index==MediaCodec.INFO_OUTPUT_FORMAT_CHANGED){if(muxing)throw new IOException("重复编码格式");track=muxer.addTrack(codec.getOutputFormat());muxer.start();muxing=true;}
   else if(index>=0){ByteBuffer data=codec.getOutputBuffer(index);if((info.flags&MediaCodec.BUFFER_FLAG_CODEC_CONFIG)!=0)info.size=0;if(info.size>0&&muxing&&data!=null){data.position(info.offset);data.limit(info.offset+info.size);muxer.writeSampleData(track,data,info);}codec.releaseOutputBuffer(index,false);if((info.flags&MediaCodec.BUFFER_FLAG_END_OF_STREAM)!=0)return;}
   else if(!eos||android.os.SystemClock.elapsedRealtime()>deadline)return;
  }
 }
 public void close(){
  if(codec!=null){try{if(!failed){int index=codec.dequeueInputBuffer(100000);if(index>=0){codec.queueInputBuffer(index,0,0,lastUs+1,MediaCodec.BUFFER_FLAG_END_OF_STREAM);drain(true);}}}catch(Throwable e){failed=true;sink.recordingFailed("U 盘录像封口失败："+e.getMessage());}try{codec.stop();}catch(Throwable ignored){}try{codec.release();}catch(Throwable ignored){}codec=null;}
  boolean sealed=false;if(muxer!=null){try{if(muxing&&!failed){muxer.stop();sealed=true;}}catch(Throwable e){failed=true;sink.recordingFailed("U 盘 MP4 封口失败："+e.getMessage());}try{muxer.release();}catch(Throwable ignored){}muxer=null;}
  if(descriptor!=null){try{if(sealed)Os.fsync(descriptor.getFileDescriptor());}catch(Exception e){failed=true;sink.recordingFailed("U 盘写入同步失败："+e.getMessage());}try{descriptor.close();}catch(IOException e){failed=true;sink.recordingFailed("U 盘文件关闭失败："+e.getMessage());}descriptor=null;}
  if(document!=null){try{if(sealed&&!failed){String name=locked?filename.replace(".mp4","_locked.mp4"):filename;Uri target=DocumentsContract.renameDocument(context.getContentResolver(),document,name);if(target==null)throw new IOException("无法完成录像文件命名");sink.status("U 盘录像已保存："+name);}else DocumentsContract.deleteDocument(context.getContentResolver(),document);}catch(Exception e){failed=true;sink.recordingFailed("U 盘录像保存失败："+e.getMessage());}document=null;}muxing=false;
 }
 public void lock(){if(document!=null&&!failed){locked=true;sink.status("通道 "+channel+" 已标记锁定，封口后保留在 U 盘");}}
}
