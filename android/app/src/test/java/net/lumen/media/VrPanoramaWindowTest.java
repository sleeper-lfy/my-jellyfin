package net.lumen.media;

import android.app.Application;
import android.content.Context;
import android.hardware.Sensor;
import android.hardware.SensorEvent;
import android.hardware.SensorManager;
import android.view.MotionEvent;
import android.view.View;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.annotation.Config;
import org.robolectric.shadows.ShadowSensor;
import org.robolectric.shadows.ShadowSensorManager;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=33)
public class VrPanoramaWindowTest {
    static final class Controls implements VrVideoView.Listener {
        int gestureEvents, viewChanges;
        public void ready(){}
        public void lost(){}
        public void failed(String reason){fail(reason);}
        public void tap(){}
        public void zoom(float fov){}
        public boolean gesture(View view, MotionEvent event){gestureEvents++;return true;}
        public void viewChanged(){viewChanges++;}
    }

    // Android game rotation vector for a vertical phone turned by heading / elevation.
    private static SensorEvent pose(double heading,double elevation,long timestamp){
        double z=Math.toRadians(-heading)*.5,x=Math.toRadians(90+elevation)*.5;
        SensorEvent event=ShadowSensorManager.createSensorEvent(4);
        event.values[0]=(float)(Math.cos(z)*Math.sin(x));
        event.values[1]=(float)(Math.sin(z)*Math.sin(x));
        event.values[2]=(float)(Math.sin(z)*Math.cos(x));
        event.values[3]=(float)(Math.cos(z)*Math.cos(x));
        event.timestamp=timestamp;
        return event;
    }

    @Test public void singleEyeRetainsLiveViewAndRebasesTrackingOnReturn(){
        Application app=RuntimeEnvironment.getApplication();
        ShadowSensorManager sensors=Shadows.shadowOf((SensorManager)app.getSystemService(Context.SENSOR_SERVICE));
        Sensor rotation=ShadowSensor.newInstance(Sensor.TYPE_GAME_ROTATION_VECTOR);
        sensors.addSensor(rotation);
        VrVideoView view=new VrVideoView(app,new Controls());
        view.setTrackingParameters(1,0,false);
        view.setViewAngles(20,-5);
        view.configure(true,true,true,true);
        view.onResume();
        try {
            assertEquals(2,view.viewportCount());
            assertTrue(sensors.hasListener(view,rotation));
            view.onSensorChanged(pose(0,0,1));
            view.onSensorChanged(pose(30,15,20_000_001));
            view.setProjection(false,false,true);
            assertEquals(1,view.viewportCount());
            assertFalse(sensors.hasListener(view,rotation));
            assertEquals(50,view.getViewYaw(),.01);
            assertEquals(10,view.getViewPitch(),.01);
            // A sample queued before unregister must not affect the flat window.
            view.onSensorChanged(pose(-70,-15,40_000_001));
            view.setViewAngles(65,12);
            view.setProjection(false,false,false);
            assertEquals(2,view.viewportCount());
            assertTrue(sensors.hasListener(view,rotation));
            view.onSensorChanged(pose(-70,-15,60_000_001));
            view.setProjection(false,false,true);
            assertEquals(65,view.getViewYaw(),.01);
            assertEquals(12,view.getViewPitch(),.01);
        } finally {
            view.onPause();
            view.release();
        }
    }

    private static void drag(VrVideoView view){
        int[] actions={MotionEvent.ACTION_DOWN,MotionEvent.ACTION_MOVE,MotionEvent.ACTION_UP};
        for(int i=0;i<actions.length;i++){
            MotionEvent event=MotionEvent.obtain(1,1+i*10,actions[i],i==0?200:100,100,0);
            try{assertTrue(view.onTouchEvent(event));}finally{event.recycle();}
        }
    }

    @Test public void ordinaryGesturesOwnSwipesUntilViewAdjustmentIsExplicitlyEnabled(){
        Controls controls=new Controls();
        VrVideoView view=new VrVideoView(RuntimeEnvironment.getApplication(),controls);
        try {
            view.setSwipeSeeking(false); // An independent VR setting must not intercept ordinary swipes.
            view.setProjection(false,false,true);
            drag(view);
            assertEquals(3,controls.gestureEvents);
            assertEquals(0,view.getViewYaw(),0);
            view.setWindowAdjusting(true);
            view.setProjection(false,false,true);
            drag(view);
            assertEquals(3,controls.gestureEvents);
            assertEquals(1,controls.viewChanges);
            assertEquals(15,view.getViewYaw(),.01);
            view.setWindowAdjusting(false);
            drag(view);
            assertEquals(6,controls.gestureEvents);
            view.setWindowAdjusting(true);
            view.setProjection(false,false,false);
            view.setProjection(false,false,true);
            drag(view);
            assertEquals(9,controls.gestureEvents);
            assertEquals(15,view.getViewYaw(),.01);
        } finally {
            view.release();
        }
    }
}
