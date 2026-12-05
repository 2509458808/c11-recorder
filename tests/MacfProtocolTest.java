import cn.personal.c11recorder.MacfProtocol;
import java.nio.*;
public class MacfProtocolTest {
 public static void main(String[] args) {
  byte[] h=new byte[240]; ByteBuffer b=ByteBuffer.wrap(h).order(ByteOrder.LITTLE_ENDIAN);
  b.put(new byte[]{77,65,67,70}).putInt(2).putInt(4).putInt(8);
  for(int i=0;i<4;i++) b.putInt(i+1).putInt(1280).putInt(960).putInt(2560).putInt(2457600).putInt(2).putInt(i*2);
  if(MacfProtocol.handshake(h,240,8).length!=4) throw new AssertionError();
  bad(()->MacfProtocol.handshake(h,239,8)); bad(()->MacfProtocol.handshake(h,240,7));
  h[0]=0; bad(()->MacfProtocol.handshake(h,240,8)); h[0]=77;
  h[4]=1; bad(()->MacfProtocol.handshake(h,240,8));h[4]=2;
  b.putInt(16+28+24,0);bad(()->MacfProtocol.handshake(h,240,8));b.putInt(16+28+24,2);
  b.putInt(28,2559);bad(()->MacfProtocol.handshake(h,240,8));b.putInt(28,2560);
  byte[] f=new byte[36];ByteBuffer.wrap(f).order(ByteOrder.LITTLE_ENDIAN).put(new byte[]{77,65,67,70}).putInt(3).putInt(1).putInt(1);
  if(MacfProtocol.frame(f,0,36,MacfProtocol.handshake(h,240,8))!=1)throw new AssertionError();
  f[12]=2;bad(()->MacfProtocol.frame(f,0,36,MacfProtocol.handshake(h,240,8)));
  bad(()->MacfProtocol.frame(f,0,35,MacfProtocol.handshake(h,240,8)));
  System.out.println("MACF protocol: 9 validation cases passed");
 }
 static void bad(Runnable r){try{r.run();}catch(IllegalArgumentException expected){return;}throw new AssertionError("invalid input accepted");}
}
