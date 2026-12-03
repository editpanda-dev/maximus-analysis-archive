// 카카오 지도 JavaScript SDK를 한 번만 불러온다. 키는 브라우저에 공개되는 JavaScript 키이고,
// 카카오 개발자 콘솔 > 앱 > 플랫폼 > Web 에 등록한 도메인에서만 동작한다.
/* eslint-disable @typescript-eslint/no-explicit-any */
declare global { interface Window { kakao?: any } }

export const kakaoJsKey: string = import.meta.env.VITE_KAKAO_JS_KEY || ""
let loading: Promise<any> | null = null

export function loadKakaoMaps(): Promise<any> {
  if (!kakaoJsKey) return Promise.reject(new Error("no key"))
  if (loading) return loading
  loading = new Promise((resolve, reject) => {
    if (window.kakao?.maps?.load) return window.kakao.maps.load(() => resolve(window.kakao))
    const s = document.createElement("script")
    s.src = `https://dapi.kakao.com/v2/maps/sdk.js?appkey=${encodeURIComponent(kakaoJsKey)}&autoload=false`
    s.async = true
    s.onload = () => window.kakao?.maps?.load ? window.kakao.maps.load(() => resolve(window.kakao)) : reject(new Error("sdk"))
    s.onerror = () => { loading = null; reject(new Error("sdk")) }
    document.head.appendChild(s)
  })
  return loading
}
