package cn.personal.c11recorder;
import java.nio.*;
import java.util.*;
/** The reference capture ABI: little-endian MACF v2 handshake / type 3 frames. */
public final class MacfProtocol {
 public static final class Channel {
  public final int id,width,height,stride,bytes,buffers,offset;
  Channel(int a,int b,int c,int d,int e,int f,int g){id=a;width=b;height=c;stride=d;bytes=e;buffers=f;offset=g;}
 }
 public static Channel[] handshake(byte[] data,int length,int fdCount){
  if(length<240||length>data.length||fdCount<4||fdCount>128)throw new IllegalArgumentException("Invalid handshake length/descriptors");
  ByteBuffer b=ByteBuffer.wrap(data,0,length).order(ByteOrder.LITTLE_ENDIAN);
  if(b.getInt()!=0x4643414d||b.getInt()!=2||b.getInt()!=4||b.getInt()!=fdCount)throw new IllegalArgumentException("Expected MACF v2 / four channels / matching descriptors");
  Channel[] out=new Channel[4];HashSet<Integer> ids=new HashSet<>();boolean[] used=new boolean[fdCount];
  for(int i=0;i<4;i++){
   Channel c=new Channel(b.getInt(),b.getInt(),b.getInt(),b.getInt(),b.getInt(),b.getInt(),b.getInt());
   if(c.id<0||!ids.add(c.id)||c.width<1280||c.width>8192||c.height<960||c.height>8192||c.stride<2560||c.stride>65536||c.bytes<(long)c.stride*959+2560||c.buffers<1||c.buffers>32||c.offset<0||c.offset>fdCount-c.buffers)throw new IllegalArgumentException("Invalid channel geometry or descriptors");
   for(int j=c.offset;j<c.offset+c.buffers;j++){if(used[j])throw new IllegalArgumentException("Overlapping descriptors");used[j]=true;}
   out[i]=c;
  }
  for(boolean owned:used)if(!owned)throw new IllegalArgumentException("Unassigned descriptor");
  return out;
 }
 public static int frame(byte[] data,int offset,int length,Channel[] channels){
  if(offset<0||length<36||offset>data.length-36)throw new IllegalArgumentException("Truncated frame");
  ByteBuffer b=ByteBuffer.wrap(data).order(ByteOrder.LITTLE_ENDIAN);
  if(b.getInt(offset)!=0x4643414d||b.getInt(offset+4)!=3)throw new IllegalArgumentException("Invalid frame header");
  int id=b.getInt(offset+8),slot=b.getInt(offset+12);
  for(Channel c:channels)if(c.id==id){if(slot<0||slot>=c.buffers)throw new IllegalArgumentException("Invalid buffer slot");return c.offset+slot;}
  throw new IllegalArgumentException("Unknown channel");
 }
}
