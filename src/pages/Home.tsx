import { Link } from "react-router-dom";

export default function Home() {
    return (
        <main className="flex min-h-screen flex-col items-center justify-center p-24">
            <h1 className="text-4xl font-bold">FeedrStream</h1>
            <p className="mt-4 text-xl text-muted-foreground">
                Your self-hosted YouTube subscription manager.
            </p>
            <div className="mt-8 flex gap-4">
                <Link
                    to="/videos"
                    className="bg-foreground text-background px-6 py-3 rounded font-bold hover:opacity-90 transition-opacity"
                >
                    Browse Videos
                </Link>
                <Link
                    to="/channels"
                    className="border border-muted text-foreground px-6 py-3 rounded font-bold hover:bg-muted/50 transition-colors"
                >
                    Manage Channels
                </Link>
                <Link
                    to="/player"
                    className="border border-muted text-foreground px-6 py-3 rounded font-bold hover:bg-muted/50 transition-colors"
                >
                    Player
                </Link>
            </div>
        </main>
    );
}
