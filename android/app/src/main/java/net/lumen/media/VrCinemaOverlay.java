package net.lumen.media;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.PorterDuff;
import android.graphics.Typeface;
import android.opengl.GLES20;
import android.opengl.GLUtils;
import java.util.Locale;

/** Timeline artwork shared by both eyes in cinema and VR180. */
final class VrCinemaOverlay {
    static final float SIDE_PADDING = .055f;
    record Frame(boolean reticle, boolean visible, float dwell, float fraction, long position, long duration,
                 float anchorYaw, float anchorPitch, String bookmark, BookmarkWheel wheel) {
        Frame(boolean reticle,boolean visible,float dwell,float fraction,long position,long duration,
              float yaw,float pitch,String bookmark){
            this(reticle,visible,dwell,fraction,position,duration,yaw,pitch,bookmark,null);
        }
        static final Frame HIDDEN = new Frame(false, false, 0, -1, 0, 0, 0, 0, null);
    }

    private static final int WIDTH = 768, HEIGHT = 144;
    private static final float TRACK_Y = HEIGHT * VrCinemaGaze.HUD_ABOVE_TRACK
        / (VrCinemaGaze.HUD_ABOVE_TRACK + VrCinemaGaze.HUD_BELOW_TRACK);
    private static final int ACCENT = 0xff7adeff, TEXT = 0xffeef6ff;
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private Bitmap bitmap;
    private Canvas canvas;
    private String bookmark;
    private BookmarkWheel wheel;
    private int texture;
    private long positionSecond = -1, durationSecond, targetSecond;
    private int playedPixel, countdown;
    private float targetFraction;

    void newGlContext() { texture = 0; }

    void bind(Frame frame) {
        long position = Math.max(0, frame.position) / 1000;
        long duration = frame.duration / 1000;
        long target = frame.fraction >= 0 ? Math.round((double)frame.fraction * frame.duration) / 1000 : -1;
        int played = (int)Math.round(Math.min(1, Math.max(0, (double)frame.position / frame.duration)) * WIDTH);
        int remaining = frame.fraction >= 0 ? (int)Math.ceil((1 - frame.dwell) * VrCinemaGaze.DWELL_MS / 100.0) : 0;
        GLES20.glActiveTexture(GLES20.GL_TEXTURE1);
        boolean create = texture == 0;
        if (create) {
            int[] ids = new int[1];
            GLES20.glGenTextures(1, ids, 0);
            texture = ids[0];
            GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, texture);
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MIN_FILTER, GLES20.GL_LINEAR);
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MAG_FILTER, GLES20.GL_LINEAR);
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_S, GLES20.GL_CLAMP_TO_EDGE);
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_T, GLES20.GL_CLAMP_TO_EDGE);
        } else {
            GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, texture);
        }
        boolean resize=(wheel==null)!=(frame.wheel==null);
        if (create || !java.util.Objects.equals(wheel,frame.wheel) || !java.util.Objects.equals(bookmark,frame.bookmark) || position != positionSecond || duration != durationSecond || played != playedPixel
                || target != targetSecond || frame.fraction != targetFraction || remaining != countdown) {
            if(resize)bitmap=null;
            wheel=frame.wheel;
            bookmark=frame.bookmark;
            positionSecond = position;
            durationSecond = duration;
            playedPixel = played;
            targetSecond = target;
            targetFraction = frame.fraction;
            countdown = remaining;
            draw();
            if (create || resize) GLUtils.texImage2D(GLES20.GL_TEXTURE_2D, 0, bitmap, 0);
            else GLUtils.texSubImage2D(GLES20.GL_TEXTURE_2D, 0, 0, 0, bitmap);
        }
        GLES20.glActiveTexture(GLES20.GL_TEXTURE0);
    }

    private void draw() {
        if (bitmap == null) {
            bitmap = Bitmap.createBitmap(WIDTH, wheel==null?HEIGHT:BookmarkWheel.SIZE, Bitmap.Config.ARGB_8888);
            canvas = new Canvas(bitmap);
            paint.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        }
        float left = WIDTH * SIDE_PADDING / (2 * (VrCinemaGaze.TRACK_HALF_WIDTH + SIDE_PADDING));
        float right = WIDTH - left;
        float played = left + (right - left) * playedPixel / WIDTH;
        canvas.drawColor(0, PorterDuff.Mode.CLEAR);
        if(wheel!=null){wheel.draw(canvas);return;}
        paint.setColor(0xe5121e2b);
        canvas.drawRoundRect(1, 1, WIDTH - 1, HEIGHT - 1, 21, 21, paint);
        if(bookmark!=null){
            paint.setTextAlign(Paint.Align.CENTER);
            paint.setTextSize(38);
            paint.setColor(ACCENT);
            String[] lines=bookmark.split("\n",2);
            String label=android.text.TextUtils.ellipsize(lines[0],new android.text.TextPaint(paint),WIDTH-52,android.text.TextUtils.TruncateAt.END).toString();
            canvas.drawText(label,WIDTH/2f,60,paint);
            paint.setTextSize(27);
            paint.setColor(TEXT);
            canvas.drawText(lines.length==2?lines[1]:"← → 选择     中键确认     返回或 Select 关闭",WIDTH/2f,114,paint);
            return;
        }
        paint.setColor(0xff506276);
        canvas.drawRoundRect(left, TRACK_Y - 4, right, TRACK_Y + 4, 4, 4, paint);
        paint.setColor(ACCENT);
        canvas.drawRoundRect(left, TRACK_Y - 4, played, TRACK_Y + 4, 4, 4, paint);
        canvas.drawCircle(played, TRACK_Y, 7, paint);
        paint.setTextSize(33);
        paint.setColor(TEXT);
        paint.setTextAlign(Paint.Align.LEFT);
        canvas.drawText(clock(positionSecond), left, 105, paint);
        if(targetSecond<0){
            paint.setTextAlign(Paint.Align.CENTER);
            canvas.drawText("↓ 书签",WIDTH/2f,105,paint);
        }
        paint.setTextAlign(Paint.Align.RIGHT);
        canvas.drawText(clock(durationSecond), right, 105, paint);

        if (targetSecond >= 0) {
            float target = left + (right - left) * targetFraction;
            String label = clock(targetSecond);
            float labelHalfWidth = paint.measureText(label) / 2 + 14;
            float labelX = Math.max(labelHalfWidth + 8, Math.min(WIDTH - labelHalfWidth - 8, target));
            paint.setColor(0xff29485d);
            canvas.drawRoundRect(labelX - labelHalfWidth, 3, labelX + labelHalfWidth, 44, 10, 10, paint);
            paint.setColor(TEXT);
            paint.setTextAlign(Paint.Align.CENTER);
            canvas.drawText(label, labelX, 35, paint);
            paint.setColor(ACCENT);
            paint.setTextSize(29);
            canvas.drawText(String.format(Locale.ROOT, "还需 %d.%d 秒", countdown / 10, countdown % 10), WIDTH / 2f, 105, paint);
        }
    }

    static String clock(long seconds) {
        return seconds >= 3600 ? String.format(Locale.ROOT, "%d:%02d:%02d", seconds / 3600, seconds / 60 % 60, seconds % 60)
            : String.format(Locale.ROOT, "%d:%02d", seconds / 60, seconds % 60);
    }
}
