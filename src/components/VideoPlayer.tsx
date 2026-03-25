import { useEffect, useRef, useState, useCallback } from "react";

interface VideoPlayerProps {
    videoId: string;
}

interface StreamData {
    video: string;
    audio?: string;
    vcodec?: string;
    acodec?: string;
    height?: number;
    width?: number;
}

/**
 * Universal Video Player with Safari HLS native support.
 *
 * Safari/iOS path:  Native HLS via AVPlayer
 *   → GET /api/stream/live/{videoId}/playlist.m3u8
 *   → Safari handles HLS natively without any JS library
 *   → Hardware-accelerated HEVC 4K decoding on Apple devices
 *
 * Chrome/Firefox path:  Dual-stream with JS audio sync
 *   → GET /api/stream?v=ID&format=json  (separate video + audio URLs)
 *   → Browser decodes natively (AV1, VP9, H.264)
 *   → Audio synced via JavaScript events
 *
 * Fallback path:  ffmpeg transcoded MP4
 *   → GET /api/stream/mp4?v=ID
 */

// Detect Safari/iOS (needs native HLS instead of dual-stream)
function isAppleDevice(): boolean {
    if (typeof navigator === "undefined") return false;
    const ua = navigator.userAgent;
    // Safari without Chrome = real Safari (not Chrome on Mac)
    const isSafari = /Safari/.test(ua) && !/Chrome/.test(ua) && !/Edg/.test(ua);
    const isIOS = /iPhone|iPad|iPod/.test(ua);
    // iPadOS 13+ reports as Mac, detect via touch + Safari
    const isIPadOS = isSafari && navigator.maxTouchPoints > 1;
    return isSafari || isIOS || isIPadOS;
}

export default function VideoPlayer({ videoId }: VideoPlayerProps) {
    const videoRef = useRef<HTMLVideoElement>(null);
    const audioRef = useRef<HTMLAudioElement>(null);

    const [streamData, setStreamData] = useState<StreamData | null>(null);
    const [mode, setMode] = useState<"loading" | "hls" | "dual" | "fallback">("loading");
    const [error, setError] = useState<string | null>(null);

    // Detect Apple device once on mount
    const useHLS = isAppleDevice();

    // ── Initialize player based on device type ──
    useEffect(() => {
        const videoElement = videoRef.current;
        if (!videoElement) return;

        let cancelled = false;
        setMode("loading");
        setStreamData(null);
        setError(null);

        const initStream = async () => {
            // Always fetch from API - server detects Apple devices and returns HLS URL
            try {
                const res = await fetch(`/api/stream?v=${videoId}&format=json`);
                if (!res.ok) throw new Error("Failed to resolve stream URLs");
                const data = await res.json();

                if (cancelled) return;

                // Server returns useHLS: true for Apple devices
                if (data.useHLS && data.hlsUrl) {
                    console.log("Server returned HLS URL for Apple device:", data.hlsUrl);
                    setStreamData({ video: data.hlsUrl });
                    setMode("hls");
                    return;
                }

                // Client-side Apple detection as backup
                if (useHLS) {
                    console.log("Client detected Apple device, using native HLS");
                    setMode("hls");
                    return;
                }

                if (!data.video) throw new Error("No video URL returned");

                setStreamData(data as StreamData);
                setMode("dual");
            } catch (err: any) {
                console.error("Stream init failed:", err);
                if (!cancelled) setMode("fallback");
            }
        };

        initStream();

        return () => {
            cancelled = true;
            if (videoElement) {
                videoElement.removeAttribute("src");
                videoElement.load();
            }
        };
    }, [videoId, useHLS]);

    // ── Set video src when streamData ready (dual-stream only) ──
    useEffect(() => {
        const videoElement = videoRef.current;
        if (!videoElement || mode !== "dual" || !streamData) return;
        videoElement.src = streamData.video;
        videoElement.load();
    }, [mode, streamData]);

    // ── Handle playback error → fall back to ffmpeg remux ──
    const handleVideoError = useCallback(() => {
        const videoElement = videoRef.current;
        if (!videoElement) return;
        const mediaError = videoElement.error;

        // HLS error on Safari → fall back to transcoded MP4
        if (mode === "hls" && mediaError && mediaError.code !== 1) {
            console.warn(`HLS error (code ${mediaError.code}), falling back to ffmpeg transcode`);
            setMode("fallback");
            setStreamData(null);
        }
        // Dual-stream error → fall back to ffmpeg remux
        else if (mode === "dual" && mediaError && mediaError.code !== 1) {
            console.warn(
                `Dual-stream error (code ${mediaError.code}), falling back to ffmpeg remux`
            );
            setMode("fallback");
            setStreamData(null);
        } else if (mode === "fallback" && mediaError && mediaError.code !== 1) {
            setError(`Toisto epäonnistui (virhe ${mediaError.code}).`);
        }
    }, [mode]);

    // ── Audio sync (dual-stream only) ──
    useEffect(() => {
        const videoElement = videoRef.current;
        const audioElement = audioRef.current;
        if (!videoElement || !audioElement || mode !== "dual" || !streamData?.audio) return;

        const syncThreshold = 0.25;
        const syncAudio = () => {
            if (Math.abs(audioElement.currentTime - videoElement.currentTime) > syncThreshold) {
                audioElement.currentTime = videoElement.currentTime;
            }
        };

        const handlePlay = () => audioElement.play().catch(() => { });
        const handlePause = () => audioElement.pause();
        const handleSeeked = () => { audioElement.currentTime = videoElement.currentTime; };
        const handleWaiting = () => audioElement.pause();
        const handlePlaying = () => { syncAudio(); handlePlay(); };
        const handleRateChange = () => { audioElement.playbackRate = videoElement.playbackRate; };

        videoElement.addEventListener("play", handlePlay);
        videoElement.addEventListener("pause", handlePause);
        videoElement.addEventListener("seeked", handleSeeked);
        videoElement.addEventListener("waiting", handleWaiting);
        videoElement.addEventListener("playing", handlePlaying);
        videoElement.addEventListener("ratechange", handleRateChange);
        const driftInterval = setInterval(syncAudio, 3000);

        return () => {
            videoElement.removeEventListener("play", handlePlay);
            videoElement.removeEventListener("pause", handlePause);
            videoElement.removeEventListener("seeked", handleSeeked);
            videoElement.removeEventListener("waiting", handleWaiting);
            videoElement.removeEventListener("playing", handlePlaying);
            videoElement.removeEventListener("ratechange", handleRateChange);
            clearInterval(driftInterval);
        };
    }, [mode, streamData]);

    // ── Volume sync (dual-stream only) ──
    useEffect(() => {
        const videoElement = videoRef.current;
        const audioElement = audioRef.current;
        if (!videoElement || !audioElement || mode !== "dual") return;

        const handleVolumeChange = () => {
            audioElement.volume = videoElement.volume;
            audioElement.muted = videoElement.muted;
        };
        videoElement.addEventListener("volumechange", handleVolumeChange);
        return () => videoElement.removeEventListener("volumechange", handleVolumeChange);
    }, [mode]);

    if (error) {
        return (
            <div className="w-full aspect-video flex items-center justify-center bg-black/80 rounded-xl">
                <p className="text-red-500 font-semibold">{error}</p>
            </div>
        );
    }

    // Compute video source URL based on mode
    const getVideoSrc = () => {
        if (mode === "hls") {
            // Native HLS for Safari/iOS - AVPlayer handles this directly
            // Use server-provided URL if available, otherwise default
            return streamData?.video || `/api/stream/live/${videoId}/playlist.m3u8`;
        }
        if (mode === "fallback") {
            // FFmpeg transcoded MP4 fallback
            return `/api/stream/mp4?v=${videoId}`;
        }
        // Dual-stream mode: src is set via useEffect
        return undefined;
    };

    return (
        <div className="relative w-full aspect-video bg-black rounded-xl overflow-hidden shadow-2xl">
            {mode === "dual" && streamData?.audio && (
                <audio ref={audioRef} src={streamData.audio} preload="auto" />
            )}

            <video
                ref={videoRef}
                src={getVideoSrc()}
                className="w-full h-full"
                controls
                playsInline
                preload="auto"
                poster={`https://i.ytimg.com/vi/${videoId}/maxresdefault.jpg`}
                onError={handleVideoError}
            />

            {mode === "loading" && (
                <div className="absolute inset-0 flex items-center justify-center text-white/50 bg-black/50 backdrop-blur-sm pointer-events-none">
                    <div className="flex flex-col items-center gap-3">
                        <div className="w-10 h-10 border-4 border-white/20 border-t-white rounded-full animate-spin" />
                        <span className="text-sm">Loading video...</span>
                    </div>
                </div>
            )}
        </div>
    );
}
