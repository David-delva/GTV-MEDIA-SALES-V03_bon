import { apiUrl } from '../services/api';

export type MediaCategoryImage = {
  src: string;
  alt: string;
};

// Visuels par défaut (formats sans image envoyée par l'administration).
const STUDIO: MediaCategoryImage = { src: '/images/Gabon-TV.jpg', alt: 'Plateau de Gabon Télévisions.' };
const ANTENNE: MediaCategoryImage = { src: '/images/login_page.jpg', alt: 'Diffusion à l’antenne de Gabon Télévisions.' };

const CATEGORY_IMAGES: Record<string, MediaCategoryImage> = {
  SPOT: STUDIO,
  PARRAINAGE: ANTENNE,
  HABILLAGE: STUDIO,
  AUTRE: ANTENNE,
};

function mediaImageForCategory(category: string): MediaCategoryImage {
  return CATEGORY_IMAGES[category] ?? CATEGORY_IMAGES.AUTRE;
}

/** Visuel envoyé par l'administration pour ce format, sinon image par défaut de sa catégorie. */
export function mediaImageForFormat(format: { category: string; formatLabel: string; imageUrl: string | null }): MediaCategoryImage {
  return format.imageUrl
    ? { src: apiUrl(format.imageUrl), alt: `Visuel du format ${format.formatLabel}` }
    : mediaImageForCategory(format.category);
}
