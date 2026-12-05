package com.kaka.recorder.capture;
public final class ZeroCopyIo {
 public static final ZeroCopyIo INSTANCE=new ZeroCopyIo();
 static{System.loadLibrary("kakanative");}
 public native void nativeCloseFd(int fd);
 public native int nativeConnect(String name);
 public native int nativeCopyFrom(long addr,int offset,byte[] dest,int length);
 public native int nativeCopyRect(long addr,int stride,int top,int height,int rowBytes,byte[] dest);
 public native int nativeErrno();
 public native long nativeMapProbe(int fd,long[] size);
 public native int nativeRecvMsg(int fd,byte[] data,int[] descriptors);
 public native int nativeSetRcvBuf(int fd,int size);
 public native int nativeSetRecvTimeout(int fd,int timeout);
 public native void nativeUnmap(long addr,long size);
}
