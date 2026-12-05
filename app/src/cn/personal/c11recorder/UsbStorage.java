package cn.personal.c11recorder;
import android.content.*;
import android.database.Cursor;
import android.net.Uri;
import android.os.storage.*;
import android.provider.DocumentsContract;
import java.io.IOException;
import java.util.*;
/** Shared SAF volume validation and listing for recording, photos and playback. */
public final class UsbStorage {
 public static Uri requireTree(Context context)throws IOException {
  String saved=context.getSharedPreferences("settings",0).getString("usb","");
  if(saved.isEmpty())throw new IOException("请先授权 U 盘录像目录");
  return requireTree(context,Uri.parse(saved));
 }
 public static Uri requireTree(Context context,Uri tree)throws IOException {
  try{
   if(!"com.android.externalstorage.documents".equals(tree.getAuthority()))throw new IOException("请选择系统文件选择器中的 U 盘目录");
   String id=DocumentsContract.getTreeDocumentId(tree);int colon=id.indexOf(':');if(colon<=0)throw new IOException("无效 U 盘目录");String volumeId=id.substring(0,colon);
   boolean removable=false;StorageManager manager=(StorageManager)context.getSystemService(Context.STORAGE_SERVICE);
   for(StorageVolume volume:manager.getStorageVolumes())if(volume.isRemovable()&&volume.getUuid()!=null&&volumeId.equalsIgnoreCase(volume.getUuid())&&android.os.Environment.MEDIA_MOUNTED.equals(volume.getState()))removable=true;
   if(!removable)throw new IOException("U 盘未挂载，或所选目录属于车机存储；录像不会写入车机");
   Uri parent=DocumentsContract.buildDocumentUriUsingTree(tree,id);
   try(Cursor c=context.getContentResolver().query(parent,new String[]{DocumentsContract.Document.COLUMN_MIME_TYPE,DocumentsContract.Document.COLUMN_FLAGS},null,null,null)){
    if(c==null||!c.moveToFirst()||!DocumentsContract.Document.MIME_TYPE_DIR.equals(c.getString(0))||(c.getLong(1)&DocumentsContract.Document.FLAG_DIR_SUPPORTS_CREATE)==0)throw new IOException("U 盘目录不可写，请重新授权");
   }
   return tree;
  }catch(IOException e){throw e;}catch(Exception e){throw new IOException("U 盘授权不可用："+e.getMessage(),e);}
 }
 public static final class Clip {
  public final Uri uri;public final String name;public final long size,modified;
  Clip(Uri u,String n,long s,long m){uri=u;name=n;size=s;modified=m;}
 }
 public static ArrayList<Clip> clips(Context context,Uri tree)throws IOException {
  ArrayList<Clip> result=new ArrayList<>();
  Uri children=DocumentsContract.buildChildDocumentsUriUsingTree(tree,DocumentsContract.getTreeDocumentId(tree));
  try(Cursor c=context.getContentResolver().query(children,new String[]{DocumentsContract.Document.COLUMN_DOCUMENT_ID,DocumentsContract.Document.COLUMN_DISPLAY_NAME,DocumentsContract.Document.COLUMN_SIZE,DocumentsContract.Document.COLUMN_LAST_MODIFIED},null,null,null)){
   if(c==null)throw new IOException("无法读取 U 盘录像列表");while(c.moveToNext()){String name=c.getString(1);if(name!=null&&name.startsWith("c11_")&&name.endsWith(".mp4"))result.add(new Clip(DocumentsContract.buildDocumentUriUsingTree(tree,c.getString(0)),name,c.getLong(2),c.getLong(3)));}
  }catch(IOException e){throw e;}catch(Exception e){throw new IOException("读取 U 盘录像失败："+e.getMessage(),e);}
  result.sort((a,b)->Long.compare(b.modified,a.modified));return result;
 }
}
