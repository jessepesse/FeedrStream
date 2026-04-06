import { Link } from "react-router-dom";

export default function Home() {
    return (
        <main className="flex min-h-screen flex-col items-center justify-center p-8 sm:p-24">
            <h1 className="text-3xl sm:text-4xl font-bold text-center">FeedrStream</h1>
            <p className="mt-4 text-lg sm:text-xl text-muted-foreground text-center">
                Your self-hosted YouTube subscription manager.
            </p>
            <div className="mt-8 flex flex-col sm:flex-row gap-3 w-full sm:w-auto">
                <Link
                    to="/videos"
                    className="bg-foreground text-background px-6 py-3 rounded font-bold hover:opacity-90 transition-opacity text-center"
                >
                    Browse Videos
                </Link>
                <Link
                    to="/channels"
                    className="border border-muted text-foreground px-6 py-3 rounded font-bold hover:bg-muted/50 transition-colors text-center"
                >
                    Manage Channels
                </Link>
                <Link
                    to="/player"
                    className="border border-muted text-foreground px-6 py-3 rounded font-bold hover:bg-muted/50 transition-colors text-center"
                >
                    Player
                </Link>
            </div>
        </main>
    );
}
