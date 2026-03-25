import { useState, useEffect } from "react";
import { Link } from "react-router-dom";

interface Channel {
    id: string;
    name: string;
    addedAt: string;
}

export default function Channels() {
    const [channels, setChannels] = useState<Channel[]>([]);
    const [newId, setNewId] = useState("");
    const [newName, setNewName] = useState("");
    const [isLoading, setIsLoading] = useState(false);

    useEffect(() => {
        fetchChannels();
    }, []);

    const fetchChannels = async () => {
        try {
            const res = await fetch("/api/channels");
            if (!res.ok) throw new Error("Failed to fetch channels");
            const data = await res.json();
            setChannels(Array.isArray(data) ? data : []);
        } catch (error) {
            console.error("Error fetching channels:", error);
            setChannels([]);
        }
    };

    const handleAddChannel = async (e: React.FormEvent) => {
        e.preventDefault();
        if (!newId || !newName) return;

        setIsLoading(true);
        try {
            const res = await fetch("/api/channels", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ id: newId, name: newName }),
            });
            if (res.ok) {
                setNewId("");
                setNewName("");
                fetchChannels();
                fetch("/api/videos/sync", { method: "POST" }).catch(
                    console.error
                );
            }
        } catch (error) {
            console.error("Add failed", error);
        } finally {
            setIsLoading(false);
        }
    };

    const handleDelete = async (id: string) => {
        try {
            const res = await fetch(`/api/channels/${id}`, {
                method: "DELETE",
            });
            if (res.ok) fetchChannels();
        } catch (error) {
            console.error("Delete failed", error);
        }
    };

    const handleFileUpload = async (
        e: React.ChangeEvent<HTMLInputElement>
    ) => {
        const file = e.target.files?.[0];
        if (!file) return;

        const reader = new FileReader();
        reader.onload = async (event) => {
            const content = event.target?.result as string;
            const type = file.name.endsWith(".json") ? "json" : "csv";

            setIsLoading(true);
            try {
                const res = await fetch("/api/channels/import", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ content, type }),
                });
                if (res.ok) {
                    fetchChannels();
                    fetch("/api/videos/sync", { method: "POST" }).catch(
                        console.error
                    );
                }
            } catch (error) {
                console.error("Import failed", error);
            } finally {
                setIsLoading(false);
            }
        };
        reader.readAsText(file);
    };

    return (
        <main className="min-h-screen bg-background text-foreground p-8">
            <div className="max-w-6xl mx-auto">
                <div className="mb-6 flex items-center justify-between">
                    <h1 className="text-3xl font-bold">Channel Management</h1>
                    <Link
                        to="/"
                        className="text-sm font-medium hover:text-primary transition-colors flex items-center gap-2 bg-muted/30 px-4 py-2 rounded border border-muted/50 hover:bg-muted/50"
                    >
                        ← Back to Videos
                    </Link>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
                    <div className="space-y-8">
                        <section className="bg-muted/50 p-6 rounded-lg border border-muted h-fit">
                            <h2 className="text-xl font-semibold mb-4">
                                Manual Addition
                            </h2>
                            <form
                                onSubmit={handleAddChannel}
                                className="space-y-4"
                            >
                                <div>
                                    <label className="block text-sm font-medium mb-1">
                                        Channel ID
                                    </label>
                                    <input
                                        type="text"
                                        value={newId}
                                        onChange={(e) =>
                                            setNewId(e.target.value)
                                        }
                                        className="w-full bg-background border border-muted rounded px-3 py-2 outline-none focus:ring-2 focus:ring-primary/50"
                                        placeholder="e.g. @veritasium or UCaXmWRi8c89vBqS8b2m_6ww"
                                    />
                                </div>
                                <div>
                                    <label className="block text-sm font-medium mb-1">
                                        Display Name
                                    </label>
                                    <input
                                        type="text"
                                        value={newName}
                                        onChange={(e) =>
                                            setNewName(e.target.value)
                                        }
                                        className="w-full bg-background border border-muted rounded px-3 py-2 outline-none focus:ring-2 focus:ring-primary/50"
                                        placeholder="e.g. Veritasium"
                                    />
                                </div>
                                <button
                                    type="submit"
                                    disabled={isLoading}
                                    className="bg-foreground text-background font-bold py-2 px-6 rounded disabled:opacity-50 hover:opacity-90 transition-opacity"
                                >
                                    Add Channel
                                </button>
                            </form>
                        </section>

                        <section className="bg-muted/50 p-6 rounded-lg border border-muted h-fit">
                            <h2 className="text-xl font-semibold mb-4">
                                Import Subscriptions
                            </h2>
                            <p className="text-sm text-muted-foreground mb-4">
                                Upload your Google Takeout subscriptions CSV or
                                JSON file.
                            </p>
                            <input
                                type="file"
                                accept=".csv,.json"
                                onChange={handleFileUpload}
                                className="block w-full text-sm file:mr-4 file:py-2 file:px-4 file:rounded file:border-0 file:text-sm file:font-semibold file:bg-primary/10 file:text-primary hover:file:bg-primary/20"
                            />
                        </section>
                    </div>

                    <section className="bg-muted/50 p-6 rounded-lg border border-muted h-fit">
                        <h2 className="text-xl font-semibold mb-4">
                            Subscribed Channels ({channels.length})
                        </h2>
                        <div className="space-y-2 max-h-[600px] overflow-y-auto pr-2">
                            {channels.map((channel) => (
                                <div
                                    key={channel.id}
                                    className="flex items-center justify-between p-3 bg-muted/30 rounded border border-muted/50 hover:border-muted transition-colors"
                                >
                                    <div>
                                        <div className="font-medium">
                                            {channel.name}
                                        </div>
                                        <div className="text-xs text-muted-foreground">
                                            {channel.id}
                                        </div>
                                    </div>
                                    <button
                                        onClick={() =>
                                            handleDelete(channel.id)
                                        }
                                        className="text-sm text-red-500 hover:text-red-400 font-medium px-2 py-1"
                                    >
                                        Remove
                                    </button>
                                </div>
                            ))}
                            {channels.length === 0 && (
                                <p className="text-muted-foreground italic">
                                    No channels added yet.
                                </p>
                            )}
                        </div>
                    </section>
                </div>
            </div>
        </main>
    );
}
