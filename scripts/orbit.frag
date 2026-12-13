#version 330
// City Arc Skill | Shared circular track in design pixels. +y points down.
// Camera roll is about the real circle centre, far below the visible raster.
uniform sampler2D outgoing;
uniform sampler2D incoming;
uniform float phase, angularStep, travel, gleam;
// Inverse sampling: -1 advances the picture clockwise (right), +1 left.
uniform float turnSign, renderScale;
uniform vec2 drift;
uniform vec2 zoom;
out vec4 pixel;
#ifdef VERTICAL
const vec2 size = vec2(1080.,1920.);
const float R = 1580., CY = 2540.;
#else
const vec2 size = vec2(1920.,1080.);
const float R = 2960., CY = 3505.;
#endif
const float PI = 3.141592653589793;
const float h = size.x*.5;
float sq(float a){return a*a;}
float bow(float x){return CY-sqrt(max(0., R*R-x*x));}
float gauss(float a){return exp(-a*a);}

// Normalised film gate correction. A point on the rim maps exactly to the
// rim at every viewing angle. The far sky and near foreground taper toward
// the unchanged top and bottom crop, so there are no padded or reflected edges.
vec2 project(vec2 v, float a, float mag, float d, float z, float edgeMix){
    float c=cos(a), s=sin(a);
    float rawX=v.x*c+v.y*s;
    float u=rawX/mag;
    float y=(CY-v.y*c+v.x*s);
    float dest=bow(u);
    y+=dest-bow(rawX);
    float yFixed=dest+z*(z<0.?dest:size.y-dest);
    y=mix(y,yFixed,edgeMix);
    return vec2(u+h, dest+(y-dest)/mag)/size;
}
void main(){
    vec2 pos=gl_FragCoord.xy/renderScale;
    vec2 v=vec2(pos.x-h,CY-pos.y);
    float onArc=bow(v.x);
    float z=(pos.y-onArc)/(pos.y<onArc?onArc:size.y-onArc);
    float edgeMix=smoothstep(0.12,1.,abs(z));
    float r=length(v);
    float dh=r-R;
    if(phase<0.) {
        vec2 st=project(v,turnSign*drift.x,zoom.x,dh,z,edgeMix);
        pixel=vec4(texture(outgoing,st).rgb,1.);
        return;
    }
    float az=turnSign*atan(v.x/v.y);
    float outer=asin(min(1.,(h-.5)/r));
    float span=travel;
#ifdef VERTICAL
    // Near the high corners there is less angular coverage than at the rim.
    span=min(span,1.73*outer);
#endif
    float diff=abs(dh);
    float soft=mix(0.019,0.128,smoothstep(0.,440.,diff));
    float bend=0.044*smoothstep(5.,510.,diff)-0.008;
    // Exposure integration in angle, not a straight horizontal blur.
    vec3 sum=vec3(0.);
    float weight=0.;
    int samples=angularStep>.006 ? 15 : 5;
    for(int j=0; j<samples; j++){
        float k=(float(j)+.5)/float(samples)-.5;
        float w=1.-1.45*k*k;
        float f=clamp(phase+k*angularStep,0.,1.);
        float p=.5-.5*cos(PI*f);
        float gate=sin(PI*p);
        // Limit the blend to the interval where both sectors have image data.
        float allowed=max(0.00001,(2.*outer-span)*min(p,1.-p));
        float width=max(.000001,min(soft,allowed*.82));
        float gap=az+(2.*p-1.)*outer;
        gap-=clamp(bend*gate,-allowed+width,allowed-width);
        float f2=smoothstep(-width,width,gap);
        vec3 c=vec3(0.);
        if(f2<1.)c+=texture(outgoing,project(v,turnSign*(p*span+drift.x),zoom.x,dh,z,edgeMix)).rgb*(1.-f2);
        if(f2>0.)c+=texture(incoming,project(v,turnSign*((p-1.)*span+drift.y),zoom.y,dh,z,edgeMix)).rgb*f2;
        // A grazing glint follows the tangent for just a fraction of a beat.
        float spot=gauss(gap*9.5);
        float light=gate*gleam*(spot*(.26*gauss(dh/2.3)+.12*gauss(dh/16.)+.048*gauss(dh/78.))+
            .12*gauss(gap*37.)*gauss(dh/6.));
        c+=(vec3(1.)-c)*vec3(.46,.81,1.)*light;
        sum+=w*c;
        weight+=w;
    }
    pixel=vec4(sum/weight,1.);
}
