import { useState } from "react";
import { Link } from "react-router-dom";
import ExternalPlayer from "@/components/ExternalPlayer";

export default function Player() {
    const [url, setUrl] = useState("");
    const [activeUrl, setActiveUrl] = useState("");

    const handlePlay = () => {
        if (!url.trim()) return;
        setActiveUrl(url.trim());
    };

    const handleKeyDown = (e: React.KeyboardEvent) => {
        if (e.key === "Enter") handlePlay();
    };

    return (
        <div className="min-h-screen bg-background flex flex-col">
            <header className="border-b border-muted/50 bg-background/80 backdrop-blur-md">
                <div className="container mx-auto px-4 py-4 flex items-center gap-4">
                    <Link
                        to="/"
                        className="text-muted-foreground hover:text-foreground transition-colors"
                    >
                        ← Home
                    </Link>
                    <h1 className="text-xl font-bold">Player</h1>
                    <span className="text-sm text-muted-foreground">
                        Play any video
                    </span>
                </div>
            </header>

            <div className="container mx-auto px-4 py-6">
                <div className="flex gap-3 max-w-3xl mx-auto">
                    <input
                        value={url}
                        onChange={(e) => setUrl(e.target.value)}
                        onKeyDown={handleKeyDown}
                        placeholder="Liitä video-URL (YouTube, Vimeo, Twitch, ...)"
                        className="flex-1 px-4 py-3 bg-muted/50 border border-muted rounded-lg text-foreground placeholder:text-muted-foreground focus:outline-none focus:border-foreground/50 transition-colors"
                    />
                    <button
                        onClick={handlePlay}
                        disabled={!url.trim()}
                        className="px-8 py-3 bg-foreground text-background rounded-lg font-bold hover:opacity-90 transition-opacity disabled:opacity-30 disabled:cursor-not-allowed"
                    >
                        Play
                    </button>
                </div>

                {!activeUrl && (
                    <div className="max-w-3xl mx-auto mt-8 text-center text-muted-foreground">
                        <p className="text-sm">
                            Tukee kaikkia yt-dlp:n tukemia sivustoja (~1800+):
                            YouTube, Vimeo, Twitch, Dailymotion, SoundCloud...
                        </p>
                        <div className="mt-6 flex flex-wrap justify-center gap-2">
                            {[
                                "youtube.com",
                                "vimeo.com",
                                "twitch.tv",
                                "dailymotion.com",
                                "soundcloud.com",
                                "twitter.com",
                            ].map((site) => (
                                <span
                                    key={site}
                                    className="px-3 py-1 text-xs rounded-full border border-muted/50"
                                >
                                    {site}
                                </span>
                            ))}
                        </div>
                    </div>
                )}
            </div>

            {activeUrl && (
                <div className="container mx-auto px-4 pb-8">
                    <div className="max-w-[1600px] mx-auto">
                        <ExternalPlayer videoUrl={activeUrl} quality="2160" />
                    </div>
                </div>
            )}
        </div>
    );
}
