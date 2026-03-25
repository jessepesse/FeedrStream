import { useEffect, useState, useRef, useCallback } from "react";
import { Link, useParams } from "react-router-dom";
import ExternalPlayer from "@/components/ExternalPlayer";

interface VideoDetail {
    id: string;
    title: string;
    publishedAt: string;
    thumbnailUrl: string | null;
    isWatched: boolean;
    watchProgress: number;
    channel: { id: string; name: string };
}

export default function PlayerById() {
    const { id: videoId } = useParams<{ id: string }>();
    const [video, setVideo] = useState<VideoDetail | null>(null);
    const [isLoading, setIsLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const markedWatchedRef = useRef(false);

    useEffect(() => {
        if (!videoId) return;
        async function fetchVideo() {
            try {
                const res = await fetch(`/api/videos/${videoId}`);
                if (!res.ok) {
                    setError("Video not found");
                    return;
                }
                const data = (await res.json()) as VideoDetail;
                setVideo(data);
            } catch {
                setError("Failed to load video details");
            } finally {
                setIsLoading(false);
            }
        }
        fetchVideo();
    }, [videoId]);

    // Auto-mark watched after 30s
    useEffect(() => {
        if (!videoId || !video || video.isWatched || markedWatchedRef.current)
            return;
        const timer = setTimeout(async () => {
            try {
                await fetch(`/api/videos/${videoId}`, {
                    method: "PATCH",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ isWatched: true }),
                });
                markedWatchedRef.current = true;
                setVideo((prev) =>
                    prev ? { ...prev, isWatched: true } : prev
                );
            } catch (err) {
                console.error("Failed to mark video as watched:", err);
            }
        }, 30_000);
        return () => clearTimeout(timer);
    }, [videoId, video]);

    const markWatched = useCallback(async () => {
        if (!videoId || markedWatchedRef.current) return;
        try {
            await fetch(`/api/videos/${videoId}`, {
                method: "PATCH",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ isWatched: true }),
            });
            markedWatchedRef.current = true;
            setVideo((prev) => (prev ? { ...prev, isWatched: true } : prev));
        } catch (err) {
            console.error("Failed to mark video as watched:", err);
        }
    }, [videoId]);

    const toggleWatched = async () => {
        if (!video || !videoId) return;
        const newWatched = !video.isWatched;
        await fetch(`/api/videos/${videoId}`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ isWatched: newWatched }),
        });
        markedWatchedRef.current = newWatched;
        setVideo({ ...video, isWatched: newWatched });
    };

    if (isLoading)
        return (
            <div className="min-h-screen flex items-center justify-center bg-black">
                <div className="animate-pulse text-muted-foreground">
                    Loading...
                </div>
            </div>
        );

    if (error || !video)
        return (
            <div className="min-h-screen flex flex-col items-center justify-center bg-background gap-4">
                <p className="text-red-400">{error ?? "Video not found"}</p>
                <Link
                    to="/videos"
                    className="text-sm text-muted-foreground hover:text-foreground"
                >
                    ← Back to videos
                </Link>
            </div>
        );

    const ytUrl = `https://www.youtube.com/watch?v=${videoId}`;

    return (
        <div className="min-h-screen bg-black">
            <div className="w-full max-w-[1600px] mx-auto pt-4 px-4">
                <ExternalPlayer
                    videoUrl={ytUrl}
                    poster={
                        video.thumbnailUrl ||
                        `https://i.ytimg.com/vi/${videoId}/maxresdefault.jpg`
                    }
                    quality="2160"
                    onEnded={markWatched}
                />
            </div>

            <div className="max-w-[1600px] mx-auto px-6 py-6 bg-background border-t border-muted/30">
                <div className="flex items-start justify-between gap-4">
                    <div className="flex-1 min-w-0">
                        <h1 className="text-xl font-bold leading-tight">
                            {video.title}
                        </h1>
                        <div className="mt-2 flex items-center gap-3 text-sm text-muted-foreground">
                            <Link
                                to={`/videos?channel=${video.channel.id}`}
                                className="font-medium text-foreground hover:underline"
                            >
                                {video.channel.name}
                            </Link>
                            <span>•</span>
                            <time dateTime={video.publishedAt}>
                                {new Date(
                                    video.publishedAt
                                ).toLocaleDateString("en-US", {
                                    year: "numeric",
                                    month: "long",
                                    day: "numeric",
                                })}
                            </time>
                            {video.isWatched && (
                                <>
                                    <span>•</span>
                                    <span className="text-green-400 text-xs">
                                        ✓ Watched
                                    </span>
                                </>
                            )}
                        </div>
                    </div>
                    <div className="flex items-center gap-3 flex-shrink-0">
                        <button
                            onClick={toggleWatched}
                            className={`flex items-center gap-2 px-4 py-2 rounded-full text-sm font-medium transition-colors border ${video.isWatched
                                ? "bg-green-500/10 text-green-400 border-green-500/30 hover:bg-green-500/20"
                                : "bg-muted/50 text-muted-foreground border-muted hover:text-foreground hover:border-foreground/50"
                                }`}
                        >
                            {video.isWatched
                                ? "✓ Watched"
                                : "Mark as watched"}
                        </button>
                        <Link
                            to="/videos"
                            className="px-4 py-2 rounded-full text-sm text-muted-foreground border border-muted hover:text-foreground hover:border-foreground/50 transition-colors"
                        >
                            ← Back
                        </Link>
                    </div>
                </div>
            </div>
        </div>
    );
}
