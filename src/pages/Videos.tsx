import { useState, useEffect, useRef, useCallback } from "react";
import { Link, useSearchParams } from "react-router-dom";

interface ChannelSummary {
    id: string;
    name: string;
}

interface VideoWithChannel {
    id: string;
    title: string;
    publishedAt: string;
    thumbnailUrl: string | null;
    isWatched: boolean;
    channel: ChannelSummary;
}

const PAGE_SIZE = 48;

export default function Videos() {
    const [searchParams] = useSearchParams();
    const channelFilter = searchParams.get("channel") || "";
    const watchedFilter = searchParams.get("watched") || "";

    const [videos, setVideos] = useState<VideoWithChannel[]>([]);
    const [channels, setChannels] = useState<ChannelSummary[]>([]);
    const [isLoading, setIsLoading] = useState(true);
    const [isLoadingMore, setIsLoadingMore] = useState(false);
    const [isSyncing, setIsSyncing] = useState(false);
    const [total, setTotal] = useState(0);
    const [offset, setOffset] = useState(0);
    const sentinelRef = useRef<HTMLDivElement>(null);

    // Reset when filters change
    useEffect(() => {
        setVideos([]);
        setOffset(0);
        setTotal(0);
    }, [channelFilter, watchedFilter]);

    // Fetch videos
    const fetchVideos = useCallback(
        async (currentOffset: number, append: boolean) => {
            if (append) {
                setIsLoadingMore(true);
            } else {
                setIsLoading(true);
            }
            try {
                const params = new URLSearchParams();
                if (channelFilter) params.set("channel", channelFilter);
                if (watchedFilter) params.set("watched", watchedFilter);
                params.set("limit", String(PAGE_SIZE));
                params.set("offset", String(currentOffset));

                const fetches: Promise<Response>[] = [
                    fetch(`/api/videos?${params}`),
                ];
                // Only fetch channels on first load
                if (!append) {
                    fetches.push(fetch("/api/channels"));
                }

                const responses = await Promise.all(fetches);

                if (responses[0].ok) {
                    const data = await responses[0].json();
                    if (append) {
                        setVideos((prev) => [...prev, ...data.videos]);
                    } else {
                        setVideos(data.videos);
                    }
                    setTotal(data.total);
                }

                if (!append && responses[1]?.ok) {
                    const data = await responses[1].json();
                    setChannels(Array.isArray(data) ? data : []);
                }
            } catch (err) {
                console.error("Failed to load videos:", err);
            } finally {
                setIsLoading(false);
                setIsLoadingMore(false);
            }
        },
        [channelFilter, watchedFilter]
    );

    // Initial load
    useEffect(() => {
        fetchVideos(0, false);
    }, [fetchVideos]);

    const handleSync = async () => {
        setIsSyncing(true);
        try {
            await fetch("/api/videos/sync", { method: "POST" });
            setVideos([]);
            setOffset(0);
            setTotal(0);
            await fetchVideos(0, false);
        } catch (err) {
            console.error("Sync failed:", err);
        } finally {
            setIsSyncing(false);
        }
    };

    // Infinite scroll via IntersectionObserver
    useEffect(() => {
        const sentinel = sentinelRef.current;
        if (!sentinel) return;

        const observer = new IntersectionObserver(
            (entries) => {
                if (entries[0].isIntersecting && !isLoadingMore && !isLoading) {
                    const nextOffset = videos.length;
                    if (nextOffset < total) {
                        setOffset(nextOffset);
                        fetchVideos(nextOffset, true);
                    }
                }
            },
            { rootMargin: "600px" }
        );

        observer.observe(sentinel);
        return () => observer.disconnect();
    }, [videos.length, total, isLoadingMore, isLoading, fetchVideos]);

    return (
        <div className="min-h-screen bg-background">
            {/* Header */}
            <header className="sticky top-0 z-10 bg-background/80 backdrop-blur-md border-b border-muted/50">
                <div className="container mx-auto px-4 py-3 flex items-center justify-between gap-2">
                    <div className="flex items-center gap-3 min-w-0">
                        <Link
                            to="/"
                            className="text-muted-foreground hover:text-foreground transition-colors flex-shrink-0"
                        >
                            ←
                        </Link>
                        <h1 className="text-xl font-bold truncate">Videos</h1>
                        <span className="text-sm text-muted-foreground flex-shrink-0">
                            {isLoading ? "" : `${total}`}
                        </span>
                    </div>

                    <div className="flex items-center gap-2 flex-shrink-0">
                        <button
                            onClick={handleSync}
                            disabled={isSyncing}
                            className="flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-full border border-muted text-muted-foreground hover:text-foreground hover:border-foreground/50 transition-colors disabled:opacity-50"
                        >
                            <svg className={`w-3.5 h-3.5 ${isSyncing ? "animate-spin" : ""}`} fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
                            </svg>
                            <span className="hidden sm:inline">{isSyncing ? "Syncing..." : "Sync"}</span>
                        </button>
                        <FilterLink
                            to="/videos"
                            label="All"
                            active={!watchedFilter && !channelFilter}
                        />
                        <FilterLink
                            to="/videos?watched=false"
                            label="Unwatched"
                            active={watchedFilter === "false"}
                        />
                        <FilterLink
                            to="/videos?watched=true"
                            label="Watched"
                            active={watchedFilter === "true"}
                        />
                    </div>
                </div>

                {/* Channel filter bar */}
                {channels.length > 0 && (
                    <div className="container mx-auto px-4 pb-3 flex gap-2 overflow-x-auto scrollbar-hide">
                        <FilterLink
                            to={
                                watchedFilter
                                    ? `/videos?watched=${watchedFilter}`
                                    : "/videos"
                            }
                            label="All Channels"
                            active={!channelFilter}
                            small
                        />
                        {channels.map((ch) => (
                            <FilterLink
                                key={ch.id}
                                to={`/videos?channel=${ch.id}${watchedFilter ? `&watched=${watchedFilter}` : ""}`}
                                label={ch.name}
                                active={channelFilter === ch.id}
                                small
                            />
                        ))}
                    </div>
                )}
            </header>

            {/* Video Grid */}
            <main className="container mx-auto px-4 py-6">
                {isLoading ? (
                    <div className="flex items-center justify-center py-20">
                        <div className="animate-pulse text-muted-foreground">
                            Loading...
                        </div>
                    </div>
                ) : videos.length === 0 ? (
                    <div className="flex flex-col items-center justify-center py-20 text-muted-foreground">
                        <p className="text-lg">No videos found.</p>
                        <p className="text-sm mt-2">
                            Try syncing your channels or adjusting filters.
                        </p>
                    </div>
                ) : (
                    <>
                        <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4">
                            {videos.map((video) => (
                                <VideoCard key={video.id} video={video} />
                            ))}
                        </div>

                        {/* Infinite scroll sentinel */}
                        <div ref={sentinelRef} className="h-1" />

                        {isLoadingMore && (
                            <div className="flex items-center justify-center py-8">
                                <div className="animate-pulse text-muted-foreground">
                                    Loading more...
                                </div>
                            </div>
                        )}

                        {videos.length >= total && videos.length > 0 && (
                            <div className="text-center text-sm text-muted-foreground py-8">
                                {total} videota yhteensä
                            </div>
                        )}
                    </>
                )}
            </main>
        </div>
    );
}

function VideoCard({ video }: { video: VideoWithChannel }) {
    const timeAgo = getRelativeTime(video.publishedAt);

    return (
        <Link
            to={`/player/${video.id}`}
            className="group block rounded-lg overflow-hidden bg-muted/30 border border-muted/50 hover:border-muted hover:bg-muted/50 transition-all duration-200"
        >
            {/* Thumbnail */}
            <div className="relative aspect-video bg-muted">
                {video.thumbnailUrl ? (
                    <img
                        src={video.thumbnailUrl}
                        alt={video.title}
                        loading="lazy"
                        decoding="async"
                        className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
                    />
                ) : (
                    <div className="w-full h-full flex items-center justify-center text-muted-foreground">
                        <svg
                            className="w-12 h-12"
                            fill="none"
                            stroke="currentColor"
                            viewBox="0 0 24 24"
                        >
                            <path
                                strokeLinecap="round"
                                strokeLinejoin="round"
                                strokeWidth={1.5}
                                d="M14.752 11.168l-3.197-2.132A1 1 0 0010 9.87v4.263a1 1 0 001.555.832l3.197-2.132a1 1 0 000-1.664z"
                            />
                            <path
                                strokeLinecap="round"
                                strokeLinejoin="round"
                                strokeWidth={1.5}
                                d="M21 12a9 9 0 11-18 0 9 9 0 0118 0z"
                            />
                        </svg>
                    </div>
                )}

                {/* Watched badge */}
                {video.isWatched && (
                    <div className="absolute top-2 right-2 bg-black/70 text-xs text-green-400 px-2 py-0.5 rounded">
                        ✓ Watched
                    </div>
                )}
            </div>

            {/* Info */}
            <div className="p-3">
                <h3 className="font-medium text-sm leading-snug line-clamp-2 group-hover:text-white transition-colors">
                    {video.title}
                </h3>
                <div className="mt-2 flex items-center justify-between text-xs text-muted-foreground">
                    <span className="truncate max-w-[60%]">
                        {video.channel.name}
                    </span>
                    <span>{timeAgo}</span>
                </div>
            </div>
        </Link>
    );
}

function FilterLink({
    to,
    label,
    active,
    small,
}: {
    to: string;
    label: string;
    active: boolean;
    small?: boolean;
}) {
    return (
        <Link
            to={to}
            className={`whitespace-nowrap rounded-full border transition-colors ${small ? "px-3 py-1 text-xs" : "px-4 py-1.5 text-sm"
                } ${active
                    ? "bg-foreground text-background border-foreground"
                    : "border-muted text-muted-foreground hover:border-foreground/50 hover:text-foreground"
                }`}
        >
            {label}
        </Link>
    );
}

function getRelativeTime(dateStr: string): string {
    const now = new Date();
    const date = new Date(dateStr);
    const diffMs = now.getTime() - date.getTime();
    const diffMinutes = Math.floor(diffMs / 60_000);

    if (diffMinutes < 1) return "just now";
    if (diffMinutes < 60) return `${diffMinutes}m ago`;

    const diffHours = Math.floor(diffMinutes / 60);
    if (diffHours < 24) return `${diffHours}h ago`;

    const diffDays = Math.floor(diffHours / 24);
    if (diffDays < 7) return `${diffDays}d ago`;

    const diffWeeks = Math.floor(diffDays / 7);
    if (diffWeeks < 4) return `${diffWeeks}w ago`;

    const diffMonths = Math.floor(diffDays / 30);
    return `${diffMonths}mo ago`;
}
