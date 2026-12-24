import { Dialog, DialogContent, DialogTitle } from '@/components/ui/dialog';
import { RecipePhoto } from '@/components/RecipePhoto';

/**
 * The photo on its own, as large as the screen allows and never cropped.
 *
 * Cards and the detail header have to live inside a fixed-height band, so
 * they can only ever show the photo scaled down (or, for cards, trimmed to
 * fill the band). This is the escape hatch: `object-contain` against the
 * viewport, so the whole picture is visible at whatever size fits.
 *
 * It takes either a `recipeId` (an uploaded photo, which needs the
 * authenticated blob fetch RecipePhoto does) or a plain `src` (a YouTube
 * thumbnail or other remote URL).
 *
 * Built on Dialog rather than a hand-rolled fixed overlay because it opens
 * from inside the recipe sheet: Radix keeps the nested layer above its parent
 * and returns focus on close, and a `fixed` div inside an animated sheet
 * would be positioned against the sheet's transform instead of the viewport.
 */
export const PhotoLightbox = ({ open, onOpenChange, recipeId, version, src, alt = '' }) => (
  <Dialog open={open} onOpenChange={onOpenChange}>
    <DialogContent
      className="max-w-[96vw] sm:max-w-3xl p-2 bg-black/95 border-0 [&>button]:text-white [&>button]:bg-black/40 [&>button]:rounded-full [&>button]:p-1.5"
      data-testid="photo-lightbox"
    >
      {/* Radix wants a title for the dialog; the picture is the content. */}
      <DialogTitle className="sr-only">{alt}</DialogTitle>
      {/* min-h keeps the dialog from collapsing to nothing for the frame or
          two before the photo bytes arrive. */}
      <div className="flex items-center justify-center min-h-[40vh]">
        {recipeId ? (
          <RecipePhoto
            recipeId={recipeId}
            version={version}
            alt={alt}
            eager
            className="max-w-full max-h-[85vh] w-auto h-auto object-contain"
          />
        ) : src ? (
          <img
            src={src}
            alt={alt}
            className="max-w-full max-h-[85vh] w-auto h-auto object-contain"
          />
        ) : null}
      </div>
    </DialogContent>
  </Dialog>
);

export default PhotoLightbox;
