package cn.personal.c11recorder;
import android.app.Instrumentation;
import android.content.SharedPreferences;
import android.os.Bundle;
import android.os.SystemClock;
/** ADB-only synthetic-frame test against a local fixture server, not the user's cloud server. */
public final class RemoteDemandTest extends Instrumentation {
 private Bundle arguments;
 public void onCreate(Bundle args){arguments=args;super.onCreate(args);start();}
 public void onStart(){
  Bundle result=new Bundle();SharedPreferences p=getTargetContext().getSharedPreferences("settings",0);String oldServer=p.getString("server",null),oldAccount=p.getString("remote_account",null),oldPassword=p.getString("remote_password",null);boolean hadRemote=p.contains("remote"),oldRemote=p.getBoolean("remote",false);RemoteClient client=null;int outcome=0;
  try{
   String url=arguments.getString("url"),account=arguments.getString("account"),password=arguments.getString("password");if(url==null||account==null||password==null)throw new IllegalArgumentException("Local fixture url/account/password required");
   p.edit().putString("server",url).putString("remote_account",account).putString("remote_password",password).putBoolean("remote",true).commit();
   client=new RemoteClient(getTargetContext(),new CaptureSession.Consumer(){public void frame(int ch,byte[] data,int w,int h,long time){}public void status(String message){android.util.Log.i("C11DemandTest",message);}});
   byte[] data=new byte[1280*960*2];for(int i=0;i<data.length;i+=4){data[i]=(byte)128;data[i+1]=(byte)100;data[i+2]=(byte)128;data[i+3]=(byte)100;}
   long end=SystemClock.elapsedRealtime()+32000;
   while(SystemClock.elapsedRealtime()<end){for(int ch=0;ch<4;ch++)client.frame(ch,data,1280,960,SystemClock.elapsedRealtimeNanos()/1000);Thread.sleep(100);}
   result.putString("publisher","Synthetic frame producer completed; fixture server verifies idle/view/leave traffic");outcome=-1;
  }catch(Throwable e){result.putString("error",e.getClass().getSimpleName()+": "+e.getMessage());outcome=0;}
  finally{if(client!=null)client.close();SharedPreferences.Editor restore=p.edit();if(oldServer==null)restore.remove("server");else restore.putString("server",oldServer);if(oldAccount==null)restore.remove("remote_account");else restore.putString("remote_account",oldAccount);if(oldPassword==null)restore.remove("remote_password");else restore.putString("remote_password",oldPassword);if(hadRemote)restore.putBoolean("remote",oldRemote);else restore.remove("remote");restore.commit();}
  finish(outcome,result);
 }
}
