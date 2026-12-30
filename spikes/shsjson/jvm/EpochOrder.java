// Serialise Spark 4.1.4's own ApplicationAttemptInfo with the History Server's
// mapper settings and print the order of its members, plus the order in which
// reflection returns its declared methods. Run once per JVM launch (see
// jvm/epoch_order.sh): the order is decided per JVM process.

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import com.fasterxml.jackson.module.scala.DefaultScalaModule$;
import java.lang.reflect.Method;
import java.text.SimpleDateFormat;
import java.util.*;

public class EpochOrder {
    public static void main(String[] args) throws Exception {
        ObjectMapper m = new ObjectMapper();
        m.registerModule(DefaultScalaModule$.MODULE$);
        m.enable(SerializationFeature.INDENT_OUTPUT);
        m.setDefaultPropertyInclusion(JsonInclude.Include.NON_ABSENT);
        SimpleDateFormat iso = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSS'GMT'", Locale.US);
        iso.setCalendar(Calendar.getInstance(new SimpleTimeZone(0, "GMT")));
        m.setDateFormat(iso);
        Class<?> c = Class.forName("org.apache.spark.status.api.v1.ApplicationAttemptInfo");
        Object info = c.getDeclaredConstructors()[0].newInstance(scala.Option.apply("1"), new Date(1L), new Date(2L),
            new Date(3L), 1L, "u", true, "4.1.4");
        String json = m.writeValueAsString(info);
        StringBuilder keys = new StringBuilder();
        for (String line : json.split("\n")) {
            String t = line.trim();
            if (t.startsWith("\"")) keys.append(t, 1, t.indexOf('"', 1)).append(' ');
        }
        StringBuilder meths = new StringBuilder();
        for (Method x : c.getDeclaredMethods()) if (x.getName().endsWith("Epoch")) meths.append(x.getName()).append(' ');
        System.out.println("members: " + keys.toString().trim() + " | reflection: " + meths.toString().trim());
    }
}
