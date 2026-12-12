package net.lumen.media;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.RenderEffect;
import android.graphics.Shader;
import android.os.Build;
import android.os.Handler;
import android.view.PixelCopy;
import android.view.SurfaceView;
import android.view.View;
import android.view.ViewGroup;

/** Samples only the video region behind the visible landscape controls. */
final class PlaybackBackdrop extends View {
    private final Paint paint = new Paint(Paint.FILTER_BITMAP_FLAG);
    private final RectF destination = new RectF();
    private Bitmap displayed, writing;
    private boolean inFlight;
    private int revision;

    PlaybackBackdrop(Context context) {
        super(context);
        setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
        if (Build.VERSION.SDK_INT >= 31) {
            float radius = 20 * getResources().getDisplayMetrics().density;
            setRenderEffect(RenderEffect.createBlurEffect(radius, radius, Shader.TileMode.CLAMP));
        }
    }

    @Override protected void onMeasure(int width, int height) {
        // Its sibling sizes the panel. This layer fills the resulting bounds.
        setMeasuredDimension(MeasureSpec.getMode(width)==MeasureSpec.EXACTLY?MeasureSpec.getSize(width):0,
            MeasureSpec.getMode(height)==MeasureSpec.EXACTLY?MeasureSpec.getSize(height):0);
    }

    private static SurfaceView surface(View view) {
        if (view instanceof SurfaceView) return (SurfaceView)view;
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup)view;
            for (int i=0; i<group.getChildCount(); i++) {
                SurfaceView candidate = surface(group.getChildAt(i));
                if (candidate != null && candidate.getVisibility()==VISIBLE) return candidate;
            }
        }
        return null;
    }

    void clear() {
        revision++;
        writing = null;
        displayed = null;
        invalidate();
    }

    void sample(View video, Handler handler) {
        if (Build.VERSION.SDK_INT < 31 || inFlight || !isAttachedToWindow() || !isShown() || !isHardwareAccelerated()) return;
        SurfaceView source = surface(video);
        android.view.Surface surface=source==null?null:source.getHolder().getSurface();
        if (surface==null || !surface.isValid() || source.getWidth()<1 || source.getHeight()<1) return;

        int[] panelAt = new int[2], sourceAt = new int[2];
        getLocationInWindow(panelAt);
        source.getLocationInWindow(sourceAt);
        int offsetX = panelAt[0]-sourceAt[0], offsetY = panelAt[1]-sourceAt[1];
        Rect intersection = new Rect(offsetX, offsetY, offsetX+getWidth(), offsetY+getHeight());
        if (!intersection.intersect(0,0,source.getWidth(),source.getHeight())) return;
        Rect buffer = source.getHolder().getSurfaceFrame();
        if (buffer.isEmpty()) return;
        float ratioX = buffer.width()/(float)source.getWidth(), ratioY = buffer.height()/(float)source.getHeight();
        Rect pixels = new Rect((int)(intersection.left*ratioX),(int)(intersection.top*ratioY),
            (int)Math.ceil(intersection.right*ratioX),(int)Math.ceil(intersection.bottom*ratioY));
        int width = Math.min(256, Math.max(1, intersection.width()/4));
        int height = Math.max(1, Math.round(width*intersection.height()/(float)intersection.width()));
        if (writing==null || writing.getWidth()!=width || writing.getHeight()!=height)
            writing = Bitmap.createBitmap(width,height,Bitmap.Config.ARGB_8888);
        Bitmap sample = writing;
        int ticket = revision;
        inFlight = true;
        try {
            PixelCopy.request(source,pixels,sample,result->{
                inFlight = false;
                if (result!=PixelCopy.SUCCESS || ticket!=revision || !isShown()) return;
                writing = displayed;
                displayed = sample;
                destination.set(intersection.left-offsetX,intersection.top-offsetY,
                    intersection.right-offsetX,intersection.bottom-offsetY);
                invalidate();
            },handler);
        } catch (IllegalArgumentException | IllegalStateException error) {
            // The compositor may detach the video surface during rotation.
            inFlight = false;
        }
    }

    @Override protected void onDraw(Canvas canvas) {
        if (displayed!=null) canvas.drawBitmap(displayed,null,destination,paint);
    }
}
