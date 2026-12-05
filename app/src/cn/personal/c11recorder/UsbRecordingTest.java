package cn.personal.c11recorder;
import android.app.Instrumentation;
import android.content.*;
import android.net.Uri;
import android.os.*;
import android.os.storage.*;
import android.provider.DocumentsContract;
import java.io.File;
import java.util.*;
/** Explicit ADB fixture: isolated settings, no internal recorder output allowed. */
public final class UsbRecordingTest extends Instrumentation {
 private Bundle args;
 public void onCreate(Bundle values){super.onCreate(values);args=values;start();}
 public void onStart(){int code=-1;Bundle result=new Bundle();Context base=getTargetContext();SharedPreferences settings=base.getSharedPreferences("usb_recording_test",0);ArrayList<Uri> created=new ArrayList<>();Recorder[] recorders=new Recorder[4];
  try{
   Context context=new ContextWrapper(base){public SharedPreferences getSharedPreferences(String name,int mode){return settings;}public File getExternalFilesDir(String type){throw new AssertionError("Recorder attempted internal storage");}public File getFilesDir(){throw new AssertionError("Recorder attempted internal storage");}};
   StringBuilder volumes=new StringBuilder();for(StorageVolume v:((StorageManager)base.getSystemService(Context.STORAGE_SERVICE)).getStorageVolumes())volumes.append(v.getUuid()).append(" removable=").append(v.isRemovable()).append(" state=").append(v.getState()).append('\n');result.putString("volumes",volumes.toString());
   settings.edit().clear().commit();final ArrayList<String> failures=new ArrayList<>();CaptureSession.Consumer sink=new CaptureSession.Consumer(){public void frame(int c,byte[] data,int w,int h,long t){}public void status(String m){}public void recordingFailed(String m){failures.add(m);}};
   byte[] uyvy=new byte[640*480*2];for(int i=0;i<uyvy.length;i+=4){uyvy[i]=(byte)128;uyvy[i+1]=(byte)100;uyvy[i+2]=(byte)128;uyvy[i+3]=(byte)100;}
   for(int i=0;i<4;i++){recorders[i]=new Recorder(context,i,sink);recorders[i].frame(uyvy,640,480,1000000,20,15);recorders[i].close();recorders[i]=null;}if(failures.size()!=4)throw new AssertionError("No-grant must fail four recorders: "+failures);result.putString("no_grant","4 channels rejected, no internal storage calls");
   settings.edit().putString("usb","content://com.android.externalstorage.documents/tree/primary%3ADownload").commit();failures.clear();recorders[0]=new Recorder(context,0,sink);recorders[0].frame(uyvy,640,480,2000000,20,15);recorders[0].close();recorders[0]=null;if(failures.isEmpty())throw new AssertionError("Internal tree accepted");result.putString("internal_tree","internal storage rejected without fallback");
   String requested=args.getString("tree","");if(!requested.isEmpty()){
    Uri tree=Uri.parse(requested);settings.edit().putString("usb",requested).commit();UsbStorage.requireTree(context);ArrayList<UsbStorage.Clip> before=UsbStorage.clips(context,tree);HashSet<String> existing=new HashSet<>();for(UsbStorage.Clip clip:before)existing.add(clip.name);
    failures.clear();for(int i=0;i<4;i++)recorders[i]=new Recorder(context,i,sink);long start=SystemClock.elapsedRealtimeNanos()/1000;
    for(int n=0;n<48;n++){long time=start+n*50000+(n>=24?16000000:0);for(Recorder r:recorders)r.frame(uyvy,640,480,time,20,15);if(n==10)recorders[2].lock();Thread.sleep(50);}for(int i=0;i<4;i++){recorders[i].close();recorders[i]=null;}
    ArrayList<UsbStorage.Clip> after=UsbStorage.clips(context,tree);int count=0;boolean locked=false;for(UsbStorage.Clip clip:after)if(!existing.contains(clip.name)){created.add(clip.uri);if(clip.size<=0)throw new AssertionError("Empty MP4");android.media.MediaMetadataRetriever metadata=new android.media.MediaMetadataRetriever();try{metadata.setDataSource(context,clip.uri);if(metadata.extractMetadata(android.media.MediaMetadataRetriever.METADATA_KEY_DURATION)==null)throw new AssertionError("Unsealed MP4");}finally{metadata.release();}count++;if(clip.name.contains("_ch2_")&&clip.name.contains("_locked.mp4"))locked=true;}
    if(!failures.isEmpty()||count!=8||!locked)throw new AssertionError("8 sealed MP4 + lock expected, got "+count+" "+failures);result.putString("direct_recording","4 channels, 2 segments each; sealed SAF MP4 readable; lock preserved; no internal output");
    failures.clear();recorders[0]=new Recorder(context,0,sink);for(int n=0;n<8;n++){recorders[0].frame(uyvy,640,480,start+20000000+n*50000,20,15);Thread.sleep(50);}settings.edit().remove("usb").commit();recorders[0].frame(uyvy,640,480,start+21000000,20,15);recorders[0].close();recorders[0]=null;if(failures.size()!=1)throw new AssertionError("Revoked selection must suspend recorder");for(UsbStorage.Clip clip:UsbStorage.clips(context,tree))if(!existing.contains(clip.name)&&!created.contains(clip.uri))created.add(clip.uri);result.putString("grant_removed","active recorder stopped on directory removal, no internal fallback");
   }
  }catch(Throwable e){result.putString("error",e.toString());code=0;}finally{for(Recorder r:recorders)if(r!=null)r.close();for(Uri uri:created)try{DocumentsContract.deleteDocument(base.getContentResolver(),uri);}catch(Exception ignored){}settings.edit().clear().commit();}finish(code,result);
 }
}
