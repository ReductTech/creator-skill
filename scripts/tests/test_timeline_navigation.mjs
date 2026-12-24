import {test} from 'node:test';
import assert from 'node:assert/strict';
import {wheelZoom,zoomScroll} from '../../player-preview/preview/timelineNavigation.ts';

test('wheel up zooms in and wheel down zooms out',()=>{
 assert.ok(wheelZoom(2,-60,0,200)>2);
 assert.ok(wheelZoom(2,60,0,200)<2);
 assert.equal(wheelZoom(1,120,0,200),1);
 assert.equal(wheelZoom(8,-120,0,200),8);
});
test('line and page wheel units normalize to pixels',()=>{
 assert.equal(wheelZoom(2,-3,1,200),wheelZoom(2,-48,0,200));
 assert.equal(wheelZoom(2,-1,2,100),wheelZoom(2,-100,0,100));
});
test('zoom preserves the time beneath the pointer',()=>{
 const oldWidth=2400,oldScroll=400,pointerX=350,newWidth=4800;
 const fraction=(oldScroll+pointerX)/oldWidth;
 const newScroll=zoomScroll(fraction,newWidth,pointerX,1200);
 assert.equal((newScroll+pointerX)/newWidth,fraction);
 assert.equal(zoomScroll(fraction,oldWidth,pointerX,1200),oldScroll);
});
test('scroll position clamps at both timeline boundaries',()=>{
 assert.equal(zoomScroll(0,2400,350,1200),0);
 assert.equal(zoomScroll(1,2400,0,1200),1200);
 assert.equal(zoomScroll(.5,1200,600,1200),0);
});
test('wheel zoom remains finite for large input deltas',()=>{
 assert.ok(Number.isFinite(wheelZoom(2,-100000,0,200)));
 assert.ok(wheelZoom(2,-100000,0,200)<=8);
});
