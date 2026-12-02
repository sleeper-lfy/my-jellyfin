package net.lumen.media;

import org.json.JSONObject;

final class MediaDates {
    private MediaDates() {}

    static String label(JSONObject work) {
        String day = work.isNull("release_date") ? "" : work.optString("release_date", "");
        if (!day.isEmpty()) return day;
        int year = work.optInt("year", 0);
        return year > 0 ? Integer.toString(year) : "";
    }
}
