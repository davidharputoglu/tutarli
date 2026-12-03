// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 David HARPUTOGLU
// Photos prises au téléphone : remises dans le bon sens et réduites avant l'envoi (plus rapide en 4G,
// et la lecture OCR n'a pas besoin de plus de 3000 pixels pour une page A4).

const MAX_SIDE = 3000;

export async function shrinkPhoto(file) {
  if (!/^image\/(jpeg|png|webp|heic|heif)$/i.test(file.type) || file.size < 1_500_000) return file;
  try {
    const bmp = await createImageBitmap(file, { imageOrientation: 'from-image' });
    const k = Math.min(1, MAX_SIDE / Math.max(bmp.width, bmp.height));
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(bmp.width * k);
    canvas.height = Math.round(bmp.height * k);
    canvas.getContext('2d').drawImage(bmp, 0, 0, canvas.width, canvas.height);
    bmp.close?.();
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.9));
    if (!blob || blob.size >= file.size) return file;
    return new File([blob], file.name.replace(/\.[^.]+$/, '') + '.jpg', { type: 'image/jpeg', lastModified: file.lastModified });
  } catch {
    return file;  // format que le navigateur ne sait pas ouvrir : envoyé tel quel
  }
}

export const isImageName = (name) => /\.(png|jpe?g|tiff?|bmp|webp|gif|heic|heif)$/i.test(name ?? '');

/** Téléphone ou tablette : l'appareil photo est proposé directement. */
export const touchDevice = () => typeof matchMedia !== 'undefined' && matchMedia('(pointer: coarse)').matches;
