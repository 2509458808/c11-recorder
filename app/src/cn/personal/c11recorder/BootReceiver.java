package cn.personal.c11recorder;
import android.content.*;
public final class BootReceiver extends BroadcastReceiver {
 public void onReceive(Context c,Intent i){if("android.intent.action.BOOT_COMPLETED".equals(i.getAction())&&c.getSharedPreferences("settings",0).getBoolean("boot",false)){try{c.startForegroundService(new Intent(c,CaptureService.class));}catch(RuntimeException ignored){}}}
}
