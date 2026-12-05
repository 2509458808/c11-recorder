package com.kaka.recorder.sentry;
import android.content.res.AssetManager;
public final class NativeDetector {
 public static final NativeDetector INSTANCE=new NativeDetector();
 static{System.loadLibrary("kakanative");}
 public native long nativeInit(AssetManager assets,String param,String bin);
 public native float[] nativeDetect(long handle,byte[] uyvy,int width,int height,int mode,float threshold,float nms);
 public native void nativeRelease(long handle);
 public native int nativeSetInputSize(long handle,int width,int height);
 public native String nativeLastError();
 public native String nativeDiagnostics();
 public native boolean nativeOmpBroken();
 public native boolean nativeSetStderrLog(String path);
}
