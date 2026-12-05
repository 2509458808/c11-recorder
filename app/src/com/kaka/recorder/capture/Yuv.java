package com.kaka.recorder.capture;
public final class Yuv {
 public static final Yuv INSTANCE=new Yuv();
 static{System.loadLibrary("kakanative");}
 public static native void nv12ToArgb(byte[] source,int[] output,int w,int h,int stride);
 public static native void uyvyToArgbScaled(byte[] source,int[] output,int w,int h,int outW,int outH,int flip);
 public static native void uyvyToNv12(byte[] source,int srcWidth,byte[] output,int width,int height);
}
