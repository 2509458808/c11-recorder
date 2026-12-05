import io.nayuki.qrcodegen.QrCode;
import java.awt.image.BufferedImage;
import java.io.File;
import javax.imageio.ImageIO;

public final class QrCodeTest {
 public static void main(String[] args)throws Exception{
  String address="http://127.0.0.1:8888/#account=car1";
  QrCode qr=QrCode.encodeText(address,QrCode.Ecc.MEDIUM);
  int scale=8,size=(qr.size+8)*scale;
  BufferedImage image=new BufferedImage(size,size,BufferedImage.TYPE_INT_RGB);
  for(int y=0;y<size;y++)for(int x=0;x<size;x++)image.setRGB(x,y,qr.getModule(x/scale-4,y/scale-4)?0:0xFFFFFF);
  ImageIO.write(image,"png",new File("build/qr-test.png"));
  System.out.println(address);
 }
}
