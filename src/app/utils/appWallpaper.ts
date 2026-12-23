/**
 * Shared wallpaper preferences for the Login screen and the in-app workspace
 * (Dashboard + Moon Studio / WolfMoon).
 */

export type AppWallpaper = 'spline' | 'asteroid' | 'off';
export type LoginWallpaper = 'topography' | 'asteroid' | 'spline';

// Shared with Moon Studio and Dashboard so one choice applies to both.
export const APP_WALLPAPER_KEY = 'moon_wolf_3d_bg';
export const LOGIN_WALLPAPER_KEY = 'moon_login_wallpaper';

export function readAppWallpaper(): AppWallpaper {
  try {
    const stored = localStorage.getItem(APP_WALLPAPER_KEY);
    if (stored === 'asteroid') return 'asteroid';
    if (stored === 'false' || stored === 'off') return 'off';
    if (stored === 'true' || stored === 'spline') return 'spline';
    return 'spline';
  } catch {
    return 'spline';
  }
}

export function saveAppWallpaper(mode: AppWallpaper): void {
  try {
    localStorage.setItem(APP_WALLPAPER_KEY, mode);
  } catch {}
}

export function nextAppWallpaper(current: AppWallpaper): AppWallpaper {
  if (current === 'spline') return 'asteroid';
  if (current === 'asteroid') return 'off';
  return 'spline';
}

export function readLoginWallpaper(): LoginWallpaper {
  try {
    const stored = localStorage.getItem(LOGIN_WALLPAPER_KEY);
    if (stored === 'topography' || stored === 'asteroid' || stored === 'spline') {
      return stored;
    }
    return 'topography';
  } catch {
    return 'topography';
  }
}

export function saveLoginWallpaper(mode: LoginWallpaper): void {
  try {
    localStorage.setItem(LOGIN_WALLPAPER_KEY, mode);
  } catch {}
}

export function nextLoginWallpaper(current: LoginWallpaper): LoginWallpaper {
  if (current === 'topography') return 'asteroid';
  if (current === 'asteroid') return 'spline';
  return 'topography';
}
