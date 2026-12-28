#pragma once
// Adapt the small SDL3 drawing surface used by Offroad HD to EmuELEC SDL2.
#include <SDL2/SDL.h>
#include <SDL2/SDL_image.h>
#include <algorithm>
#include <cmath>
#include <memory>
using SDL_SharedObject = void;
using SDL_IOStream = SDL_RWops;
#define SDL_SCALEMODE_NEAREST SDL_ScaleModeNearest
#define SDL_SCALEMODE_LINEAR SDL_ScaleModeLinear
#define SDL_DestroySurface SDL_FreeSurface
#define SDL_GetCurrentRenderOutputSize SDL_GetRendererOutputSize
#define SDL_RenderClipEnabled SDL_RenderIsClipEnabled
#define SDL_GetRenderClipRect SDL_RenderGetClipRect
#define SDL_SetRenderClipRect SDL_RenderSetClipRect
inline SDL_Surface *SDL_CreateSurface(int w, int h, Uint32 f) {
    return SDL_CreateRGBSurfaceWithFormat(0, w, h, 32, f);
}
inline SDL_Surface *SDL_ConvertSurface(SDL_Surface *s, Uint32 f) {
    return SDL_ConvertSurfaceFormat(s, f, 0);
}
inline SDL_IOStream *SDL_IOFromConstMem(const void *p, size_t n) {
    return SDL_RWFromConstMem(p, static_cast<int>(n));
}
inline SDL_Surface *SDL_LoadPNG_IO(SDL_RWops *rw, bool close) {
    auto s = IMG_LoadPNG_RW(rw);
    if (close)
        SDL_RWclose(rw);
    return s;
}
inline bool SDL_SavePNG(SDL_Surface *s, const char *p) { return IMG_SavePNG(s, p) == 0; }
inline Uint8 channel(float v) { return Uint8(std::clamp(v, 0.f, 1.f) * 255.f + 0.5f); }
inline void SDL_SetTextureColorModFloat(SDL_Texture *t, float r, float g, float b) {
    SDL_SetTextureColorMod(t, channel(r), channel(g), channel(b));
}
inline void SDL_SetTextureAlphaModFloat(SDL_Texture *t, float a) {
    SDL_SetTextureAlphaMod(t, channel(a));
}
inline void SDL_GetTextureSize(SDL_Texture *t, float *w, float *h) {
    int x = 0, y = 0;
    SDL_QueryTexture(t, nullptr, nullptr, &x, &y);
    *w = x;
    *h = y;
}
inline void SDL_RenderFillRect(SDL_Renderer *r, const SDL_FRect *p) { SDL_RenderFillRectF(r, p); }
inline void SDL_RenderFillRects(SDL_Renderer *r, const SDL_FRect *p, int n) {
    SDL_RenderFillRectsF(r, p, n);
}
inline SDL_Rect rectFor(const SDL_FRect &p) {
    return {int(std::round(p.x)), int(std::round(p.y)), int(std::round(p.w)), int(std::round(p.h))};
}
inline bool SDL_RenderTexture(SDL_Renderer *r, SDL_Texture *t, const SDL_FRect *s,
                              const SDL_FRect *d) {
    SDL_Rect src = s ? rectFor(*s) : SDL_Rect{};
    return SDL_RenderCopyF(r, t, s ? &src : nullptr, d) == 0;
}
inline bool SDL_RenderTextureRotated(SDL_Renderer *r, SDL_Texture *t, const SDL_FRect *s,
                                     const SDL_FRect *d, double a, const SDL_FPoint *p,
                                     SDL_RendererFlip flip) {
    SDL_Rect src = s ? rectFor(*s) : SDL_Rect{};
    return SDL_RenderCopyExF(r, t, s ? &src : nullptr, d, a, p, flip) == 0;
}
inline bool SDL_RenderTextureAffine(SDL_Renderer *r, SDL_Texture *t, const SDL_FRect *s,
                                    const SDL_FPoint *a, const SDL_FPoint *b, const SDL_FPoint *c) {
    float w, h;
    SDL_GetTextureSize(t, &w, &h);
    if (!w || !h)
        return false;
    SDL_Color color{255, 255, 255, 255};
    SDL_GetTextureColorMod(t, &color.r, &color.g, &color.b);
    SDL_GetTextureAlphaMod(t, &color.a);
    float u = s->x / w, v = s->y / h, u2 = (s->x + s->w) / w, v2 = (s->y + s->h) / h;
    SDL_Vertex vertices[] = {{*a, color, {u, v}},
                             {*b, color, {u2, v}},
                             {*c, color, {u, v2}},
                             {{b->x + c->x - a->x, b->y + c->y - a->y}, color, {u2, v2}}};
    int ix[] = {0, 1, 2, 1, 3, 2};
    return SDL_RenderGeometry(r, t, vertices, 4, ix, 6) == 0;
}
