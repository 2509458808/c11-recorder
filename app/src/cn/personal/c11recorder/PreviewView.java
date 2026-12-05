package cn.personal.c11recorder;
import android.content.*;
import android.graphics.*;
import android.view.*;
public final class PreviewView extends View {
 public int channel;private final Paint paint=new Paint(3);
 public PreviewView(Context c,int ch){super(c);channel=ch;setLayerType(View.LAYER_TYPE_SOFTWARE,null);}
 protected void onDraw(Canvas canvas){
  canvas.drawColor(Color.rgb(17,25,32));CaptureService s=CaptureService.current;
  boolean visible=false;if(s!=null)synchronized(s.imageLock){Bitmap image=s.images[channel];if(image!=null){float ratio=Math.min((float)getWidth()/image.getWidth(),(float)getHeight()/image.getHeight());float w=image.getWidth()*ratio,h=image.getHeight()*ratio;canvas.drawBitmap(image,null,new RectF((getWidth()-w)/2,(getHeight()-h)/2,(getWidth()+w)/2,(getHeight()+h)/2),paint);visible=true;}}
  paint.setColor(Color.WHITE);paint.setTextSize(18*getResources().getDisplayMetrics().density);canvas.drawText(new String[]{"前视","后视","左视","右视"}[channel],20,32,paint);
  if(!visible){paint.setColor(Color.rgb(140,157,171));canvas.drawText("等待真实摄像头画面",24,getHeight()/2f,paint);}postInvalidateDelayed(120);
 }
}
