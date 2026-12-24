import { useState, useRef, useEffect, useCallback } from 'react';
import { RotateCw, RotateCcw, Check, X, ZoomIn, ZoomOut, Crop, Maximize } from 'lucide-react';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { Slider } from '@/components/ui/slider';
import { useLanguage } from '@/contexts/LanguageContext';

const VIEWPORT_SIZE = 280;
const OUTPUT_SIZE = 800;
const MIN_ZOOM = 1;
const MAX_ZOOM = 4;

/**
 * Two ways to prepare a photo before it is saved:
 *
 *  - 'fit' (the default) keeps the WHOLE picture. The output keeps the
 *    photo's own aspect ratio, scaled so its longest side is OUTPUT_SIZE, so
 *    nothing is thrown away — a tall thali shot or a wide spread survives
 *    intact, just at fewer pixels.
 *  - 'crop' is the old square behaviour, for when a tight square thumbnail is
 *    actually what you want.
 *
 * 'fit' is the default because the crop was destructive and one-way: the
 * square was baked into the stored bytes at upload, so a photo whose edges
 * were cut could never be seen whole again, in the card or anywhere else.
 * Panning and zooming only mean something when there is a fixed frame to move
 * the picture inside, so in 'fit' mode they are off and rotation is the only
 * adjustment left.
 */
export default function PhotoCropper({ open, imageSrc, onCrop, onCancel }) {
  const { getLabel } = useLanguage();
  const imgRef = useRef(null);
  const viewportRef = useRef(null);
  const dragState = useRef(null);

  const [naturalSize, setNaturalSize] = useState({ w: 0, h: 0 });
  const [mode, setMode] = useState('fit');
  const [zoom, setZoom] = useState(1);
  const [rotation, setRotation] = useState(0);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [processing, setProcessing] = useState(false);

  // Reset state when a new image is loaded
  useEffect(() => {
    if (open && imageSrc) {
      setMode('fit');
      setZoom(1);
      setRotation(0);
      setPan({ x: 0, y: 0 });
    }
  }, [open, imageSrc]);

  const handleImageLoad = () => {
    const img = imgRef.current;
    if (img) {
      setNaturalSize({ w: img.naturalWidth, h: img.naturalHeight });
    }
  };

  const isFit = mode === 'fit';

  // Rotating by a quarter turn swaps which side has to fit the frame.
  const rotationDeg = ((rotation % 360) + 360) % 360;
  const quarterTurned = rotationDeg === 90 || rotationDeg === 270;
  const frameW = quarterTurned ? naturalSize.h : naturalSize.w;
  const frameH = quarterTurned ? naturalSize.w : naturalSize.h;

  // Display scale. 'crop' fills the square viewport (cover) so there is always
  // something under the frame; 'fit' shows the whole picture inside it
  // (contain), which is what the user is about to save.
  const baseScale = frameW && frameH
    ? (isFit
        ? Math.min(VIEWPORT_SIZE / frameW, VIEWPORT_SIZE / frameH)
        : Math.max(VIEWPORT_SIZE / naturalSize.w, VIEWPORT_SIZE / naturalSize.h))
    : 1;

  // Switching modes starts the adjustment over — a pan that made sense inside
  // a square frame is meaningless once the frame is the photo itself.
  const changeMode = (next) => {
    if (next === mode) return;
    setMode(next);
    setZoom(1);
    setPan({ x: 0, y: 0 });
  };

  // Pointer handlers for panning
  const onPointerDown = (e) => {
    if (isFit) return;
    e.preventDefault();
    const point = getPoint(e);
    dragState.current = { startX: point.x, startY: point.y, panX: pan.x, panY: pan.y };
  };

  const onPointerMove = (e) => {
    if (!dragState.current) return;
    e.preventDefault();
    const point = getPoint(e);
    const dx = point.x - dragState.current.startX;
    const dy = point.y - dragState.current.startY;
    setPan({ x: dragState.current.panX + dx, y: dragState.current.panY + dy });
  };

  const onPointerUp = () => {
    dragState.current = null;
  };

  // Pinch-zoom state
  const pinchState = useRef(null);

  const onTouchStart = (e) => {
    if (isFit) return;
    if (e.touches.length === 2) {
      const d = touchDistance(e.touches);
      pinchState.current = { startDist: d, startZoom: zoom };
      dragState.current = null;
    } else if (e.touches.length === 1) {
      onPointerDown(e);
    }
  };

  const onTouchMove = (e) => {
    if (isFit) return;
    if (e.touches.length === 2 && pinchState.current) {
      e.preventDefault();
      const d = touchDistance(e.touches);
      const nextZoom = clamp(
        pinchState.current.startZoom * (d / pinchState.current.startDist),
        MIN_ZOOM,
        MAX_ZOOM
      );
      setZoom(nextZoom);
    } else if (e.touches.length === 1) {
      onPointerMove(e);
    }
  };

  const onTouchEnd = (e) => {
    if (e.touches.length === 0) {
      pinchState.current = null;
      onPointerUp();
    }
  };

  const onWheel = (e) => {
    if (isFit) return;
    e.preventDefault();
    const delta = -e.deltaY * 0.002;
    setZoom((z) => clamp(z + delta * z, MIN_ZOOM, MAX_ZOOM));
  };

  const rotateLeft = () => setRotation((r) => r - 90);
  const rotateRight = () => setRotation((r) => r + 90);

  const handleApply = useCallback(async () => {
    if (!imgRef.current || !naturalSize.w) return;
    setProcessing(true);
    try {
      const canvas = document.createElement('canvas');
      // 'fit' keeps the photo's own shape; 'crop' writes the square frame.
      // Only quarter turns are reachable (the rotate buttons step by 90), so
      // the rotated size is just the natural size with its sides swapped.
      const outW = isFit ? frameW : OUTPUT_SIZE;
      const outH = isFit ? frameH : OUTPUT_SIZE;
      // Never upscale: a small photo stays its own size rather than being
      // blown up to 800px of soft pixels and a bigger payload.
      const fitScale = isFit
        ? Math.min(1, OUTPUT_SIZE / Math.max(outW, outH))
        : 1;
      canvas.width = Math.max(1, Math.round(outW * fitScale));
      canvas.height = Math.max(1, Math.round(outH * fitScale));
      const ctx = canvas.getContext('2d');
      if (!ctx) return;

      // White background to avoid transparency artifacts on JPEG
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(0, 0, canvas.width, canvas.height);

      if (isFit) {
        const drawW = naturalSize.w * fitScale;
        const drawH = naturalSize.h * fitScale;
        ctx.translate(canvas.width / 2, canvas.height / 2);
        ctx.rotate((rotation * Math.PI) / 180);
        ctx.drawImage(imgRef.current, -drawW / 2, -drawH / 2, drawW, drawH);

        const fitDataUrl = canvas.toDataURL('image/jpeg', 0.9);
        onCrop({ dataUrl: fitDataUrl, base64: fitDataUrl.split(',')[1] });
        return;
      }

      const outputScale = OUTPUT_SIZE / VIEWPORT_SIZE;
      // Mirror the CSS transform (translate -> rotate -> scale) in canvas space
      ctx.translate(OUTPUT_SIZE / 2, OUTPUT_SIZE / 2);
      ctx.translate(pan.x * outputScale, pan.y * outputScale);
      ctx.rotate((rotation * Math.PI) / 180);
      ctx.scale(zoom * outputScale, zoom * outputScale);

      const dispW = naturalSize.w * baseScale;
      const dispH = naturalSize.h * baseScale;
      ctx.drawImage(imgRef.current, -dispW / 2, -dispH / 2, dispW, dispH);

      const dataUrl = canvas.toDataURL('image/jpeg', 0.9);
      const base64 = dataUrl.split(',')[1];
      onCrop({ dataUrl, base64 });
    } finally {
      setProcessing(false);
    }
  }, [pan, rotation, zoom, baseScale, naturalSize, isFit, frameW, frameH, onCrop]);

  return (
    <Dialog open={open} onOpenChange={(v) => { if (!v) onCancel(); }}>
      <DialogContent className="max-w-md p-4 sm:p-6">
        <DialogHeader>
          <DialogTitle>{getLabel('adjustPhoto')}</DialogTitle>
        </DialogHeader>

        <div className="flex flex-col items-center gap-4">
          {/* Whole photo vs. square crop */}
          <div className="flex w-full rounded-lg bg-gray-100 p-1" role="group">
            <button
              type="button"
              onClick={() => changeMode('fit')}
              aria-pressed={isFit}
              className={`flex-1 flex items-center justify-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium transition-colors ${
                isFit ? 'bg-white text-orange-600 shadow-sm' : 'text-gray-600 hover:text-gray-800'
              }`}
              data-testid="photo-mode-fit"
            >
              <Maximize className="w-4 h-4" /> {getLabel('wholePhoto')}
            </button>
            <button
              type="button"
              onClick={() => changeMode('crop')}
              aria-pressed={!isFit}
              className={`flex-1 flex items-center justify-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium transition-colors ${
                !isFit ? 'bg-white text-orange-600 shadow-sm' : 'text-gray-600 hover:text-gray-800'
              }`}
              data-testid="photo-mode-crop"
            >
              <Crop className="w-4 h-4" /> {getLabel('cropSquare')}
            </button>
          </div>

          {/* Viewport */}
          <div
            ref={viewportRef}
            className="relative overflow-hidden bg-black rounded-xl select-none touch-none"
            style={{ width: VIEWPORT_SIZE, height: VIEWPORT_SIZE, cursor: isFit ? 'default' : 'grab' }}
            onMouseDown={onPointerDown}
            onMouseMove={onPointerMove}
            onMouseUp={onPointerUp}
            onMouseLeave={onPointerUp}
            onTouchStart={onTouchStart}
            onTouchMove={onTouchMove}
            onTouchEnd={onTouchEnd}
            onWheel={onWheel}
          >
            {imageSrc && (
              <img
                ref={imgRef}
                src={imageSrc}
                alt="Crop preview"
                onLoad={handleImageLoad}
                draggable={false}
                style={{
                  position: 'absolute',
                  left: '50%',
                  top: '50%',
                  width: naturalSize.w * baseScale,
                  height: naturalSize.h * baseScale,
                  marginLeft: -(naturalSize.w * baseScale) / 2,
                  marginTop: -(naturalSize.h * baseScale) / 2,
                  transform: `translate(${pan.x}px, ${pan.y}px) rotate(${rotation}deg) scale(${zoom})`,
                  transformOrigin: 'center',
                  willChange: 'transform',
                  pointerEvents: 'none',
                  userSelect: 'none',
                }}
              />
            )}
            {/* Grid overlay — the square frame and its thirds are only a guide
                for cropping; in fit mode the photo's own edges are the frame. */}
            <div className="pointer-events-none absolute inset-0 border-2 border-white/80 rounded-xl" />
            {!isFit && (
              <div className="pointer-events-none absolute inset-0">
                <div className="absolute left-1/3 top-0 bottom-0 border-l border-white/30" />
                <div className="absolute left-2/3 top-0 bottom-0 border-l border-white/30" />
                <div className="absolute top-1/3 left-0 right-0 border-t border-white/30" />
                <div className="absolute top-2/3 left-0 right-0 border-t border-white/30" />
              </div>
            )}
          </div>

          <p className="text-xs text-gray-500 text-center -mt-1">
            {isFit ? getLabel('wholePhotoHint') : getLabel('cropSquareHint')}
          </p>

          {/* Zoom slider — nothing to zoom into when the whole photo is kept */}
          {!isFit && (
            <div className="w-full flex items-center gap-3">
              <ZoomOut className="w-4 h-4 text-gray-500 shrink-0" />
              <Slider
                value={[zoom]}
                min={MIN_ZOOM}
                max={MAX_ZOOM}
                step={0.01}
                onValueChange={(v) => setZoom(v[0])}
                className="flex-1"
              />
              <ZoomIn className="w-4 h-4 text-gray-500 shrink-0" />
            </div>
          )}

          {/* Rotation controls */}
          <div className="flex items-center justify-center gap-3 w-full">
            <Button type="button" variant="outline" size="sm" onClick={rotateLeft}>
              <RotateCcw className="w-4 h-4 mr-1" /> {getLabel('rotateLeft')}
            </Button>
            <span className="text-xs text-gray-500 min-w-[48px] text-center">{rotationDeg}°</span>
            <Button type="button" variant="outline" size="sm" onClick={rotateRight}>
              <RotateCw className="w-4 h-4 mr-1" /> {getLabel('rotateRight')}
            </Button>
          </div>

          {/* Action buttons */}
          <div className="flex items-center justify-end gap-2 w-full pt-2">
            <Button type="button" variant="outline" onClick={onCancel} disabled={processing}>
              <X className="w-4 h-4 mr-1" /> {getLabel('cancel')}
            </Button>
            <Button type="button" onClick={handleApply} disabled={processing || !naturalSize.w}>
              <Check className="w-4 h-4 mr-1" /> {getLabel('apply')}
            </Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}

function clamp(v, min, max) {
  return Math.min(Math.max(v, min), max);
}

function getPoint(e) {
  if (e.touches && e.touches[0]) return { x: e.touches[0].clientX, y: e.touches[0].clientY };
  return { x: e.clientX, y: e.clientY };
}

function touchDistance(touches) {
  const dx = touches[0].clientX - touches[1].clientX;
  const dy = touches[0].clientY - touches[1].clientY;
  return Math.hypot(dx, dy);
}
