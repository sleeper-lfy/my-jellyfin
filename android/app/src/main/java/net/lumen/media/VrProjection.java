package net.lumen.media;

/** VR180 mappings. UV coordinates address one eye before SBS packing. */
public final class VrProjection {
    public static final float DEFAULT_FOV = 90f;
    private VrProjection() {}
    record CinemaScreen(float halfWidth, float halfHeight) {
        static CinemaScreen forAspect(float aspect) {
            float width = Math.min(.73f, .43f * aspect);
            return new CinemaScreen(width, width / aspect);
        }
    }
    public static boolean autoEnable(String kind) { return "vr".equals(kind); }
    public static float clampPitch(float value) { return Math.max(-85f, Math.min(85f, value)); }
    public static float wrap(float degrees) { return (degrees % 360 + 540) % 360 - 180; }
    public static double[] uv(double x, double y, double z, boolean fisheye, int eye, boolean swap) {
        double length = Math.sqrt(x*x + y*y + z*z);
        if (length == 0 || z < 0) return null;
        x /= length; y /= length; z /= length;
        double u, v;
        if (fisheye) {
            double radius = Math.acos(Math.min(1, z)) / Math.PI;
            double xy = Math.hypot(x, y);
            u = .5 + (xy > 0 ? radius*x/xy : 0);
            v = .5 - (xy > 0 ? radius*y/xy : 0);
        } else {
            u = .5 + Math.atan2(x, z)/Math.PI;
            v = .5 - Math.asin(Math.max(-1, Math.min(1, y)))/Math.PI;
        }
        return new double[]{(u + (swap ? 1-eye : eye))*.5, v};
    }
    public static final String FRAGMENT =
        "#extension GL_OES_EGL_image_external : require\n" +
        "precision highp float; varying vec2 uv; uniform samplerExternalOES video;" +
        "uniform mat4 texMatrix; uniform vec2 angles; uniform float aspect; uniform float tanHalfFov;" +
        "uniform float eye; uniform int fish; uniform vec2 texel; uniform bool flatVideo; uniform float videoAspect;" +
        "uniform vec2 pixelStep; uniform vec4 sampleBounds; uniform vec2 beautyAmount;" +
        "uniform bool cinema, cinemaReticle, cinemaTimeline; uniform vec2 cinemaScreen;" +
        "uniform float cinemaDwell; uniform sampler2D cinemaHud; uniform vec2 hudAnchor; uniform bool bookmarkWheel;" +
        "vec4 samplePixel(vec2 t){return texture2D(video,(texMatrix*vec4(clamp(t,sampleBounds.xy,sampleBounds.zw),0,1)).xy);}" +
        "BEAUTY_CORE\n" +
        "vec3 cinemaPixel(vec3 ray){" +
        "vec3 color=vec3(0.014,0.021,0.033);" +
        "if(ray.z>0.0001){vec2 plane=ray.xy/ray.z;vec2 screen=plane/cinemaScreen;" +
        "color+=vec3(0.018,0.027,0.038)*(1.0-smoothstep(0.4,1.25,length(plane)));" +
        "if(all(lessThanEqual(abs(screen),vec2(1.0)))){color=beauty(screen*.5+.5,beautyAmount.x,beautyAmount.y);}" +
        "else if(all(lessThanEqual(abs(plane),cinemaScreen+vec2(0.005)))){color=vec3(0.17,0.23,0.30);}}" +
        "return color;}" +
        "vec3 timelinePixel(vec3 color,vec3 ray){" +
        "if(bookmarkWheel){vec2 p=vec2(.5)+(uv-.5)*vec2(aspect,-1.0)/(.88*min(aspect,1.0));" +
        "if(length(p-.5)>.5)return color;vec4 ringColor=texture2D(cinemaHud,p);" +
        "return ringColor.rgb+color*(1.0-ringColor.a);}" +
        "float cy=cos(hudAnchor.x),sy=sin(hudAnchor.x);" +
        "vec3 local=vec3(cy*ray.x-sy*ray.z,ray.y,sy*ray.x+cy*ray.z);" +
        "float cp=cos(hudAnchor.y),sp=sin(hudAnchor.y);" +
        "local=vec3(local.x,cp*local.y-sp*local.z,sp*local.y+cp*local.z);" +
        "if(local.z>0.0001){vec2 plane=local.xy/local.z;" +
        "vec2 hud=vec2(.5+.5*plane.x/"+(VrCinemaGaze.TRACK_HALF_WIDTH+VrCinemaOverlay.SIDE_PADDING)+
            ",("+VrCinemaGaze.HUD_ABOVE_TRACK+"-plane.y)/"+(VrCinemaGaze.HUD_ABOVE_TRACK+VrCinemaGaze.HUD_BELOW_TRACK)+");" +
        "if(all(greaterThanEqual(hud,vec2(0.0)))&&all(lessThanEqual(hud,vec2(1.0)))){" +
        "vec4 overlay=texture2D(cinemaHud,hud);color=overlay.rgb+color*(1.0-overlay.a);}}" +
        "if(cinemaReticle){vec2 aim=(uv-.5)*vec2(aspect,1.0);float radius=length(aim);" +
        "float ring=cinemaDwell>0.0?0.019:0.012;" +
        "float outline=1.0-smoothstep(0.0015,0.0030,abs(radius-ring));" +
        "float dot=1.0-smoothstep(0.002,0.0035,radius);" +
        "float angle=fract(atan(aim.x,aim.y)/6.2831853+1.0);" +
        "vec3 mark=cinemaDwell<=0.0?vec3(0.93,0.97,1.0):" +
        "angle<=cinemaDwell?vec3(0.48,0.88,1.0):vec3(0.33,0.43,0.53);" +
        "color=mix(color,vec3(0.023,0.05,0.08),1.0-smoothstep(ring+0.003,ring+0.005,radius));" +
        "color=mix(color,mark,outline);color=mix(color,vec3(0.94,0.98,1.0),dot);}" +
        "return color;}" +
        "vec3 panoramaPixel(vec3 d){" +
        "if(d.z<0.0)return vec3(0.0);" +
        "vec2 t; if(fish==1){float r=acos(clamp(d.z,0.0,1.0))/3.14159265;" +
        "float l=length(d.xy); t=vec2(.5)+vec2(d.x,-d.y)*(l>0.00001?r/l:0.0);}" +
        "else{t=vec2(.5+atan(d.x,d.z)/3.14159265,.5-asin(clamp(d.y,-1.0,1.0))/3.14159265);}" +
        "t=clamp(t,texel,vec2(1.0)-texel);t.x=(t.x+eye)*.5;" +
        // Android SurfaceTexture transform accounts for decoder crop and Y orientation.
        "t.y=1.0-t.y;return beauty(t,beautyAmount.x,beautyAmount.y);}" +
        "void main(){" +
        "if(flatVideo){vec2 p=uv*2.0-1.0;if(aspect>videoAspect)p.x*=aspect/videoAspect;else p.y*=videoAspect/aspect;" +
        "if(abs(p.x)>1.0||abs(p.y)>1.0){gl_FragColor=vec4(0,0,0,1);return;}" +
        "gl_FragColor=vec4(beauty(p*.5+.5,beautyAmount.x,beautyAmount.y),1);return;}" +
        "vec2 p=uv*2.0-1.0; vec3 d=normalize(vec3(p.x*aspect*tanHalfFov,p.y*tanHalfFov,1.0));" +
        "float cp=cos(angles.y),sp=sin(angles.y),cy=cos(angles.x),sy=sin(angles.x);" +
        "d=vec3(d.x,cp*d.y+sp*d.z,-sp*d.y+cp*d.z);" +
        "d=vec3(cy*d.x+sy*d.z,d.y,-sy*d.x+cy*d.z);" +
        "vec3 color=cinema?cinemaPixel(d):panoramaPixel(d);" +
        "if(cinemaTimeline)color=timelinePixel(color,d);" +
        "gl_FragColor=vec4(color,1);}";
}
