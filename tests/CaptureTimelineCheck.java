import com.zelvia.ppg.modelcheck.CaptureTimeline;
import java.nio.file.*;
public class CaptureTimelineCheck {
 public static void main(String[] args)throws Exception{
  CaptureTimeline t=new CaptureTimeline();int gaps=0,n=0;long last=-1;
  for(String line:Files.readAllLines(Path.of(args[0])).subList(1,Files.readAllLines(Path.of(args[0])).size())){
   String[] c=line.split(",");long tick=t.append(1,Long.parseLong(c[2]));if(last>=0&&tick>last+1)gaps++;last=tick;n++;
  }
  System.out.println("Replay samples="+n+" gaps="+gaps+" duration="+((last+1)/50.0));
  if(gaps!=0||n!=4112)throw new AssertionError("Healthy burst stream split");
  t=new CaptureTimeline();t.append(1,1_000_000_000L);if(t.append(1,5_000_000_000L)<=1)throw new AssertionError("Long interruption hidden");
  System.out.println("PASS: delayed bursts preserved; long interruption retained");
 }
}
