import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Routes, Route } from "react-router-dom";
import "./globals.css";

import Home from "./pages/Home";
import Videos from "./pages/Videos";
import Channels from "./pages/Channels";
import Player from "./pages/Player";
import PlayerById from "./pages/PlayerById";
import VideoPlayer from "./pages/VideoPlayer";

ReactDOM.createRoot(document.getElementById("root")!).render(
    <React.StrictMode>
        <BrowserRouter>
            <Routes>
                <Route path="/" element={<Home />} />
                <Route path="/videos" element={<Videos />} />
                <Route path="/videos/:id" element={<VideoPlayer />} />
                <Route path="/channels" element={<Channels />} />
                <Route path="/player" element={<Player />} />
                <Route path="/player/:id" element={<PlayerById />} />
            </Routes>
        </BrowserRouter>
    </React.StrictMode>
);
