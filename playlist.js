// Use a local file via the playlist dialog, or set file to a filename in assets/music/.
const playlist = Array.from({ length: 12 }, (_, index) => ({
    title: "Track " + String(index + 1).padStart(2, "0"),
    artist: "Local music",
    winter: index === 0,
    christmas: index === 1
}));
