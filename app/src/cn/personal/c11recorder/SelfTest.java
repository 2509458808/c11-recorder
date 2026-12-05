package cn.personal.c11recorder;
import android.app.*;
import android.os.*;
import com.kaka.recorder.capture.*;
import com.kaka.recorder.sentry.*;
import java.io.*;
/** ADB-only native ABI and encoder smoke test; never substitutes test frames for camera preview. */
public final class SelfTest extends Instrumentation {
 public void onCreate(Bundle args){super.onCreate(args);start();}
 public void onStart(){Bundle result=new Bundle();long model=0;
  try{
   byte[] uyvy=new byte[1280*960*2];for(int i=0;i<uyvy.length;i+=4){uyvy[i]=(byte)128;uyvy[i+1]=(byte)100;uyvy[i+2]=(byte)128;uyvy[i+3]=(byte)100;}
   int[] argb=new int[640*480];Yuv.uyvyToArgbScaled(uyvy,argb,1280,960,640,480,0);int color=argb[100];if(Math.abs(((color>>16)&255)-((color>>8)&255))>2)throw new AssertionError("UYVY color mismatch");
   byte[] nv12=new byte[1280*960*3/2];Yuv.uyvyToNv12(uyvy,0,nv12,1280,960);if((nv12[0]&255)!=100)throw new AssertionError("UYVY luma mismatch");
   int fd=ZeroCopyIo.INSTANCE.nativeConnect("@personal_c11_missing_test");if(fd>=0){ZeroCopyIo.INSTANCE.nativeCloseFd(fd);throw new AssertionError("Unexpected test socket");}
   result.putString("native","YUV conversion and ZeroCopy JNI passed");
   NativeDetector d=NativeDetector.INSTANCE;model=d.nativeInit(getTargetContext().getAssets(),"models/yolox_s.ncnn.param","models/yolox_s.ncnn.bin");if(model==0)throw new AssertionError(d.nativeLastError());int code=d.nativeSetInputSize(model,384,256);if(code!=0)throw new AssertionError("model input "+code);float[] detections=d.nativeDetect(model,uyvy,1280,960,2560,0,0.45f);if(detections==null||detections.length%6!=0)throw new AssertionError(d.nativeLastError());result.putString("model","model initialization and inference passed");
   result.putString("encoder","Direct USB encoder checks are performed by the separate UsbRecordingTest fixture");finish(-1,result);
  }catch(Throwable e){result.putString("error",e.getClass().getSimpleName()+": "+e.getMessage());finish(0,result);}finally{if(model!=0)NativeDetector.INSTANCE.nativeRelease(model);}
 }
}
