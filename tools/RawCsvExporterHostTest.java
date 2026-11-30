import com.zelvia.ppg.modelcheck.RawCsvExporter;
import java.io.File;

/** Host-side integration probe for the exact Java exporter shipped in the Android app. */
public final class RawCsvExporterHostTest {
    public static void main(String[] args) throws Exception {
        if (args.length != 2) throw new IllegalArgumentException("samples.csv output.csv");
        long count = RawCsvExporter.export(new File(args[0]), new File(args[1]));
        System.out.println("Exported samples: " + count);
    }
}
