package com.zelvia.ppg.modelcheck;

import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.HashSet;
import java.util.Set;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

/** End-to-end host check for raw archive writing, recovery metadata and ZIP contents. */
public final class DatasetArchiveCheck {
    private static void check(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }

    public static void main(String[] args) throws Exception {
        File root=Files.createTempDirectory("dataset-archive-check").toFile();
        DatasetCaptureSession session=DatasetCaptureSession.create(root,"走路","H10-TEST","1.6.0");
        long t=session.startedMonotonicNs+100_000_000L;
        byte[] packet="PPG:10,20,1000,2000,3000\n".getBytes(StandardCharsets.US_ASCII);
        DatasetCaptureSession.PpgPoint[] points={new DatasetCaptureSession.PpgPoint(t,0,new double[]{10,20,1000,2000,3000})};
        session.recordPpgPacket(t,System.currentTimeMillis(),"192.168.4.2",1,packet,points);
        session.recordEcg(t+5_000_000L,0,123456789L,42.5f,130);
        session.recordHr(t+10_000_000L,0,72,new int[]{830,845});
        session.recordHr(t+15_000_000L,1,0,new int[]{900});
        session.recordEvent(t+20_000_000L,"BLE_DISCONNECTED","test disconnect");
        session.recordEvent(t+30_000_000L,"UDP_GAP","estimated gap");
        File archive=session.finish("STOPPED",t+40_000_000L,System.currentTimeMillis());

        String ppg=Files.readString(new File(archive,"esp32_ppg_acc.csv").toPath());
        String ecg=Files.readString(new File(archive,"polar_ecg.csv").toPath());
        String hr=Files.readString(new File(archive,"polar_hr_rr.csv").toPath());
        String events=Files.readString(new File(archive,"events.csv").toPath());
        check(ppg.contains(",10.000000,20.000000,1.000000,2.000000,3.000000,0,1,1"),"PPG/ACC values or mg-to-g conversion failed");
        check(ecg.contains(",123456789,")&&ecg.contains(",42.500000,0,130,1"),"Polar ECG columns failed");
        check(hr.contains(",72,830,0,0,1")&&hr.contains(",72,845,0,1,1"),"HR/RR expansion failed");
        check(hr.contains(",0,900,1,0,0"),"invalid zero-BPM sample was not preserved as invalid");
        check(events.contains("BLE_DISCONNECTED")&&events.contains("UDP_GAP"),"quality events missing");
        JSONObject metadata=DatasetExporter.readSession(archive);
        check(metadata.optInt("schema_version",0)==1,"dataset metadata version missing");
        check(metadata.optString("alignment_quality").equals("estimated"),"estimated alignment not documented");
        check(DatasetExporter.list(root).size()==1,"dataset archive listing failed");

        ByteArrayOutputStream bytes=new ByteArrayOutputStream();
        DatasetExporter.exportZip(archive,bytes);
        Set<String> entries=new HashSet<>();
        try(ZipInputStream zip=new ZipInputStream(new ByteArrayInputStream(bytes.toByteArray()),StandardCharsets.UTF_8)){
            ZipEntry entry;while((entry=zip.getNextEntry())!=null){entries.add(entry.getName());zip.closeEntry();}
        }
        check(entries.contains("esp32_ppg_acc.csv")&&entries.contains("polar_ecg.csv")&&entries.contains("polar_hr_rr.csv")&&entries.contains("events.csv")&&entries.contains("session.json"),"ZIP missing required dataset files");
        check(!entries.stream().anyMatch(name->name.endsWith("realtime_online.json")||name.endsWith("final_offline.json")),"model output leaked into dataset ZIP");

        DatasetCaptureSession crashed=DatasetCaptureSession.create(root,"静坐","H10-TEST","1.6.0");
        File interrupted=crashed.finish("STOPPED",System.nanoTime(),System.currentTimeMillis());
        File metaFile=new File(interrupted,"session.json");
        String json=Files.readString(metaFile.toPath()).replace("\"state\":\"STOPPED\"","\"state\":\"RECORDING\"");
        Files.writeString(metaFile.toPath(),json);
        check(DatasetExporter.recoverInterrupted(root)==1,"crash recovery did not mark unfinished session");
        check(DatasetExporter.readSession(interrupted).optString("state").equals("INTERRUPTED"),"recovered status incorrect");
        System.out.println("DATASET_ARCHIVE_PASS entries="+entries.size()+" PPG/ECG/HR/event rows verified");
    }
}
