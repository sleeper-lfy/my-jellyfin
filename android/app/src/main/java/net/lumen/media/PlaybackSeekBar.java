package net.lumen.media;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.view.MotionEvent;
import android.view.View;
import androidx.appcompat.widget.AppCompatSeekBar;

/** Landscape chrome for the platform SeekBar. The platform still handles seeking and accessibility. */
final class PlaybackSeekBar extends AppCompatSeekBar {
    interface Preview { void position(float x, float fraction); void hide(); }

    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private boolean landscape;
    private boolean hovered;
    private Preview preview;

    PlaybackSeekBar(Context context) { super(context); }

    void landscape(boolean enabled, Preview listener) {
        landscape = enabled;
        preview = listener;
        if (!enabled) hovered = false;
        invalidate();
    }

    private float fraction(float x) {
        float width = Math.max(1, getWidth() - getPaddingLeft() - getPaddingRight());
        float fraction = Math.max(0, Math.min(1, (x - getPaddingLeft()) / width));
        return getLayoutDirection() == View.LAYOUT_DIRECTION_RTL ? 1 - fraction : fraction;
    }

    @Override public boolean onHoverEvent(MotionEvent event) {
        boolean handled = super.onHoverEvent(event);
        if (!landscape || !isEnabled()) return handled;
        hovered = event.getActionMasked() != MotionEvent.ACTION_HOVER_EXIT;
        if (preview != null) {
            if (hovered) preview.position(event.getX(), fraction(event.getX()));
            else preview.hide();
        }
        invalidate();
        return true;
    }

    @Override public boolean onTouchEvent(MotionEvent event) {
        boolean handled = super.onTouchEvent(event);
        if (!handled || !landscape || preview == null) return handled;
        switch (event.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
            case MotionEvent.ACTION_MOVE: preview.position(event.getX(), fraction(event.getX())); break;
            case MotionEvent.ACTION_UP:
            case MotionEvent.ACTION_CANCEL:
                if (!hovered) preview.hide();
                break;
        }
        invalidate();
        return handled;
    }

    private float dp(float value) { return value * getResources().getDisplayMetrics().density; }

    @Override protected synchronized void onDraw(Canvas canvas) {
        if (!landscape) { super.onDraw(canvas); return; }
        boolean interactive = isEnabled() && (hovered || isPressed() || hasFocus());
        float left = getPaddingLeft(), right = getWidth() - getPaddingRight();
        float center = getHeight() / 2f, half = dp(interactive ? 3 : 2);
        float max = Math.max(1, getMax());
        float position = left + (right - left) * getProgress() / max;
        float secondary = left + (right - left) * getSecondaryProgress() / max;
        boolean rtl = getLayoutDirection() == View.LAYOUT_DIRECTION_RTL;
        if (rtl) { canvas.save(); canvas.translate(getWidth(), 0); canvas.scale(-1, 1); }
        paint.setColor(PlayerChrome.alpha(Color.WHITE, 80));
        canvas.drawRoundRect(left, center-half, right, center+half, half, half, paint);
        if (secondary > position) {
            paint.setColor(net.lumen.media.ui.theme.NativeActionTokens.onPhotoScrim(true));
            canvas.drawRoundRect(left, center-half, secondary, center+half, half, half, paint);
        }
        paint.setColor(PlayerChrome.accent());
        if (position > left) canvas.drawRoundRect(left, center-half, position, center+half, half, half, paint);
        if (interactive) {
            if (isPressed()) {
                paint.setColor(PlayerChrome.alpha(Color.WHITE, 72));
                canvas.drawCircle(position, center, dp(10), paint);
            }
            paint.setColor(Color.WHITE);
            canvas.drawCircle(position, center, dp(6), paint);
        }
        if (rtl) canvas.restore();
    }
}
