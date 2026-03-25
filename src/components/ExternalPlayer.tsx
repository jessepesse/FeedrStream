import { useEffect, useRef, useState, useCallback } from "react";

interface SponsorSegment {
    start: number;
    end: number;
    category: string;
}

interface VideoMeta {
    title: string;
    uploader: string;
    formats: number[];
    duration: string;
    subtitles: string[];
    error?: string;
}

interface ExternalPlayerProps {
    videoUrl: string;
    poster?: string;
    quality?: string;
    onEnded?: () => void;
}

const SB_COLORS: Record<string, string> = {
    selfpromo: "#ffff00",
    outro: "#0000ff",
    sponsor: "#00ff00",
    preview: "#0077ff",
    interaction: "#ff00ff",
    intro: "#00ffff",
    poi_highlight: "#ef4c9b",
    music_offtopic: "#ff9900",
};

export default function ExternalPlayer({
    videoUrl,
    poster,
    quality = "2160",
    onEnded,
}: ExternalPlayerProps) {
    const videoRef = useRef<HTMLVideoElement>(null);
    const audioRef = useRef<HTMLAudioElement>(null);
    const progressRef = useRef<HTMLDivElement>(null);
    const [meta, setMeta] = useState<VideoMeta | null>(null);
    const [segments, setSegments] = useState<SponsorSegment[]>([]);
    const [skipInfo, setSkipInfo] = useState<SponsorSegment | null>(null);
    const [isLoading, setIsLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [currentQuality, setCurrentQuality] = useState(quality);

    // Dual-stream state
    const [streamMode, setStreamMode] = useState<"loading" | "dual" | "fallback">("loading");
    const [streamData, setStreamData] = useState<{ video: string; audio?: string; height?: number; vcodec?: string } | null>(null);

    const encodedUrl = encodeURIComponent(videoUrl);

    // Extract video ID from YouTube URL
    const videoIdMatch = videoUrl.match(/(?:v=|\/)([\w-]{11})(?:\?|&|$)/);
    const videoId = videoIdMatch ? videoIdMatch[1] : null;

    // ── Fetch dual-stream URLs on mount ──
    useEffect(() => {
        if (!videoId) {
            setStreamMode("fallback");
            return;
        }
        let cancelled = false;
        setStreamMode("loading");
        setStreamData(null);

        const init = async () => {
            try {
                const res = await fetch(`/api/stream?v=${videoId}&format=json`);
                if (!res.ok) throw new Error("Failed to resolve streams");
                const data = await res.json();
                if (!data.video) throw new Error("No video URL");
                if (cancelled) return;
                setStreamData(data);
                setStreamMode("dual");
            } catch (err) {
                console.error("Dual-stream init failed:", err);
                if (!cancelled) setStreamMode("fallback");
            }
        };
        init();
        return () => { cancelled = true; };
    }, [videoId]);

    // ── Set video src when stream data is ready ──
    useEffect(() => {
        const video = videoRef.current;
        if (!video || streamMode !== "dual" || !streamData) return;
        video.src = streamData.video;
        video.load();
    }, [streamMode, streamData]);

    // ── Set fallback src ──
    useEffect(() => {
        const video = videoRef.current;
        if (!video || streamMode !== "fallback") return;
        if (videoId) {
            video.src = `/api/stream/mp4?v=${videoId}`;
        } else {
            video.src = `/api/player/video?v=${encodedUrl}&quality=${currentQuality}`;
        }
        video.load();
    }, [streamMode, videoId, encodedUrl, currentQuality]);

    // ── Audio sync (dual-stream only) ──
    useEffect(() => {
        const video = videoRef.current;
        const audio = audioRef.current;
        if (!video || !audio || streamMode !== "dual" || !streamData?.audio) return;

        const syncThreshold = 0.25;
        const syncAudio = () => {
            if (Math.abs(audio.currentTime - video.currentTime) > syncThreshold) {
                audio.currentTime = video.currentTime;
            }
        };
        const onPlay = () => audio.play().catch(() => { });
        const onPause = () => audio.pause();
        const onSeeked = () => { audio.currentTime = video.currentTime; };
        const onWaiting = () => audio.pause();
        const onPlaying = () => { syncAudio(); onPlay(); };
        const onRateChange = () => { audio.playbackRate = video.playbackRate; };

        video.addEventListener("play", onPlay);
        video.addEventListener("pause", onPause);
        video.addEventListener("seeked", onSeeked);
        video.addEventListener("waiting", onWaiting);
        video.addEventListener("playing", onPlaying);
        video.addEventListener("ratechange", onRateChange);
        const drift = setInterval(syncAudio, 3000);

        return () => {
            video.removeEventListener("play", onPlay);
            video.removeEventListener("pause", onPause);
            video.removeEventListener("seeked", onSeeked);
            video.removeEventListener("waiting", onWaiting);
            video.removeEventListener("playing", onPlaying);
            video.removeEventListener("ratechange", onRateChange);
            clearInterval(drift);
        };
    }, [streamMode, streamData]);

    // ── Volume sync (dual-stream only) ──
    useEffect(() => {
        const video = videoRef.current;
        const audio = audioRef.current;
        if (!video || !audio || streamMode !== "dual") return;
        const onVol = () => { audio.volume = video.volume; audio.muted = video.muted; };
        video.addEventListener("volumechange", onVol);
        return () => video.removeEventListener("volumechange", onVol);
    }, [streamMode]);

    // Fetch metadata
    useEffect(() => {
        let cancelled = false;
        async function loadMeta() {
            try {
                const res = await fetch(`/api/player/meta?v=${encodedUrl}`);
                if (!res.ok) throw new Error("Failed to load metadata");
                const data: VideoMeta = await res.json();
                if (data.error) throw new Error(data.error);
                if (!cancelled) {
                    setMeta(data);
                    if (data.formats?.length) {
                        const best = Math.max(...data.formats);
                        setCurrentQuality(String(best));
                    }
                }
            } catch (err: any) {
                if (!cancelled) setError(err.message);
            }
        }
        loadMeta();
        return () => { cancelled = true; };
    }, [encodedUrl]);

    // Fetch SponsorBlock
    useEffect(() => {
        let cancelled = false;
        async function loadSB() {
            try {
                const res = await fetch(`/api/player/sb?v=${encodedUrl}`);
                const data = await res.json();
                if (Array.isArray(data) && !cancelled) setSegments(data);
            } catch { /* optional */ }
        }
        loadSB();
        return () => { cancelled = true; };
    }, [encodedUrl]);

    // SponsorBlock: check active segment on timeupdate
    useEffect(() => {
        const video = videoRef.current;
        if (!video || segments.length === 0) return;

        const checkSponsor = () => {
            const time = video.currentTime;
            const active = segments.find(s => time >= s.start && time < s.end);
            setSkipInfo(active || null);
        };
        video.addEventListener("timeupdate", checkSponsor);
        return () => video.removeEventListener("timeupdate", checkSponsor);
    }, [segments]);

    // SponsorBlock: draw colored segments on custom progress bar
    useEffect(() => {
        const video = videoRef.current;
        const bar = progressRef.current;
        if (!video || !bar || segments.length === 0) return;

        const draw = () => {
            bar.querySelectorAll(".sf-seg").forEach(el => el.remove());
            const dur = video.duration || 1;
            segments.forEach(seg => {
                const el = document.createElement("div");
                el.className = "sf-seg";
                const left = (seg.start / dur) * 100;
                const width = ((seg.end - seg.start) / dur) * 100;
                el.style.cssText = `position:absolute;left:${left}%;width:${width}%;height:100%;background:${SB_COLORS[seg.category] || "#fff"};opacity:0.5;pointer-events:none;z-index:1;`;
                el.title = seg.category.replace(/_/g, " ");
                bar.appendChild(el);
            });
        };

        video.addEventListener("loadedmetadata", draw);
        if (video.duration) draw();
        return () => video.removeEventListener("loadedmetadata", draw);
    }, [segments]);

    // Handle quality change — preserve playback position
    const changeQuality = useCallback((newQ: string) => {
        const video = videoRef.current;
        if (!video || newQ === currentQuality) return;
        const time = video.currentTime;
        const wasPaused = video.paused;
        setIsLoading(true);
        setCurrentQuality(newQ);
        const restore = () => {
            video.currentTime = time;
            if (!wasPaused) video.play().catch(() => { });
        };
        setTimeout(() => video.addEventListener("loadeddata", restore, { once: true }), 0);
    }, [currentQuality]);

    const handleSkip = useCallback(() => {
        if (skipInfo && videoRef.current) {
            videoRef.current.currentTime = skipInfo.end;
            setSkipInfo(null);
        }
    }, [skipInfo]);

    // Keyboard shortcut for skip (Enter)
    useEffect(() => {
        const handleKeyDown = (e: KeyboardEvent) => {
            if (e.key === "Enter" && skipInfo) handleSkip();
        };
        window.addEventListener("keydown", handleKeyDown);
        return () => window.removeEventListener("keydown", handleKeyDown);
    }, [skipInfo, handleSkip]);

    if (error) {
        return (
            <div className="w-full aspect-video flex items-center justify-center bg-black rounded-xl">
                <p className="text-red-500 font-semibold text-center px-4">{error}</p>
            </div>
        );
    }

    return (
        <div className="relative w-full">
            {/* Hidden audio for dual-stream sync */}
            {streamMode === "dual" && streamData?.audio && (
                <audio ref={audioRef} src={streamData.audio} preload="auto" />
            )}

            {/* Loading overlay */}
            {(isLoading || streamMode === "loading") && (
                <div className="absolute inset-0 z-20 flex items-center justify-center bg-black/80 rounded-xl">
                    <div className="flex flex-col items-center gap-3">
                        <div className="w-10 h-10 border-4 border-white/20 border-t-white rounded-full animate-spin" />
                        <span className="text-sm text-white/60">Loading video...</span>
                    </div>
                </div>
            )}

            {/* Native HTML5 video */}
            <video
                ref={videoRef}
                className="w-full aspect-video bg-black rounded-xl"
                controls
                playsInline
                preload="auto"
                poster={poster}
                onCanPlay={() => {
                    setIsLoading(false);
                    videoRef.current?.play().catch(() => { });
                }}
                onLoadedData={() => setIsLoading(false)}
                onEnded={() => onEnded?.()}
                onError={(e) => {
                    const video = e.currentTarget;
                    const mediaError = video.error;
                    if (mediaError && mediaError.code !== 1) {
                        if (streamMode === "dual") {
                            console.warn(`Dual-stream error (code ${mediaError.code}), falling back to ffmpeg remux`);
                            setStreamMode("fallback");
                            setStreamData(null);
                        } else {
                            console.error("Video error:", mediaError.code, mediaError.message);
                            setError(`Playback failed (error ${mediaError.code}). Try a different quality.`);
                        }
                    }
                }}
            >
                {/* Subtitle tracks — only common languages */}
                {meta?.subtitles?.filter(lang => ["fi", "fi-orig", "en", "sv"].includes(lang)).map(lang => (
                    <track
                        key={lang}
                        kind="subtitles"
                        srcLang={lang}
                        label={lang.toUpperCase()}
                        src={`/api/player/subtitle?v=${encodedUrl}&lang=${encodeURIComponent(lang)}`}
                    />
                ))}
            </video>

            {/* SponsorBlock overlay bar */}
            <div ref={progressRef} className="relative w-full h-1 -mt-1" />

            {/* SponsorBlock skip button */}
            {skipInfo && (
                <button
                    onClick={handleSkip}
                    className="absolute bottom-20 right-4 z-30 px-4 py-2 bg-black/80 border border-white/30 rounded-lg text-white text-sm font-medium hover:bg-black/90 transition-colors flex items-center gap-2"
                >
                    Ohita{" "}
                    <span className="font-bold">{skipInfo.category.replace(/_/g, " ")}</span>
                    <span className="text-xs text-white/50">[Enter]</span>
                </button>
            )}

            {/* Quality selector + meta info */}
            {meta && (
                <div className="mt-3 flex items-center gap-3 flex-wrap">
                    <div className="flex gap-1.5">
                        {meta.formats
                            .sort((a, b) => b - a)
                            .map(fmt => (
                                <button
                                    key={fmt}
                                    onClick={() => changeQuality(String(fmt))}
                                    className={`px-3 py-1 text-xs rounded-full border transition-colors ${currentQuality === String(fmt)
                                            ? "bg-white text-black border-white"
                                            : "border-white/20 text-white/60 hover:text-white hover:border-white/50"
                                        }`}
                                >
                                    {fmt}p
                                </button>
                            ))}
                    </div>
                    <div className="flex-1 min-w-0 text-sm text-white/50 truncate">
                        {meta.title}{" "}
                        {meta.uploader && (
                            <span className="text-white/30">— {meta.uploader}</span>
                        )}
                    </div>
                </div>
            )}
        </div>
    );
}
