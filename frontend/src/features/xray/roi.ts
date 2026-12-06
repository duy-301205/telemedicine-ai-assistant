import type { XrayRoi } from './api';

export interface FitRect {
  x: number;
  y: number;
  width: number;
  height: number;
  scale: number;
}

export interface PixelBox {
  left: number;
  top: number;
  width: number;
  height: number;
}

export function computeFitRect(
  imageWidth: number,
  imageHeight: number,
  viewportWidth: number,
  viewportHeight: number,
): FitRect {
  if (imageWidth <= 0 || imageHeight <= 0 || viewportWidth <= 0 || viewportHeight <= 0) {
    return { x: 0, y: 0, width: 0, height: 0, scale: 1 };
  }
  const scale = Math.min(viewportWidth / imageWidth, viewportHeight / imageHeight);
  const width = imageWidth * scale;
  const height = imageHeight * scale;
  return {
    x: (viewportWidth - width) / 2,
    y: (viewportHeight - height) / 2,
    width,
    height,
    scale,
  };
}

export function clampPan(
  panX: number,
  panY: number,
  fitRect: FitRect,
  zoom: number,
  viewportWidth: number,
  viewportHeight: number,
): { x: number; y: number } {
  if (zoom <= 1) {
    return { x: 0, y: 0 };
  }
  const scaledW = fitRect.width * zoom;
  const scaledH = fitRect.height * zoom;
  const maxOffsetX = Math.max(0, (scaledW - viewportWidth) / 2);
  const maxOffsetY = Math.max(0, (scaledH - viewportHeight) / 2);
  const x = Math.min(maxOffsetX, Math.max(-maxOffsetX, panX));
  const y = Math.min(maxOffsetY, Math.max(-maxOffsetY, panY));
  return {
    x: x === 0 ? 0 : x,
    y: y === 0 ? 0 : y,
  };
}

export function mapRoiToFitBox(roi: XrayRoi, fitRect: FitRect): PixelBox {
  return {
    left: roi.x * fitRect.width,
    top: roi.y * fitRect.height,
    width: roi.width * fitRect.width,
    height: roi.height * fitRect.height,
  };
}
