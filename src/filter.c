#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <limits.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>
#include <unistd.h>

#include <libavformat/avformat.h>
#include <libavutil/error.h>

#if LIBAVFORMAT_VERSION_MAJOR != 60
#error "The scanner filter requires libavformat 60 headers"
#endif

static const char scanner_path[] = "/usr/lib/plexmediaserver/Plex Media Scanner.original";
static const char default_root_pairs[] = "/media=/media";

static int scanner_analysis(void)
{
    const char *enabled = getenv("PSF_ANALYZE");
    if (!enabled || strcmp(enabled, "1") != 0) {
        return 0;
    }

    char executable[sizeof(scanner_path)];
    ssize_t length = readlink("/proc/self/exe", executable, sizeof(executable));
    if (length != (ssize_t)(sizeof(scanner_path) - 1)) {
        return 0;
    }
    return memcmp(executable, scanner_path, (size_t)length) == 0;
}

static int clean_absolute_path(const char *path, size_t length)
{
    if (length < 2 || path[0] != '/') {
        return 0;
    }

    const char *end = path + length;
    const char *component = path + 1;
    for (;;) {
        const char *slash = memchr(component, '/', (size_t)(end - component));
        size_t size = (size_t)((slash ? slash : end) - component);
        if (size == 0 || (size == 1 && component[0] == '.') ||
            (size == 2 && component[0] == '.' && component[1] == '.')) {
            return 0;
        }
        if (!slash) {
            return 1;
        }
        component = slash + 1;
    }
}

static int below_root(const char *path, const char *root, size_t length)
{
    return strncmp(path, root, length) == 0 && path[length] == '/';
}

enum root_match { INVALID_ROOT_PAIRS, UNMATCHED_PATH, MATCHED_PATH };

static enum root_match match_root_pair(const char *input, const char *resolved)
{
    const char *pair = getenv("PSF_ROOT_PAIRS");
    if (!pair) {
        pair = default_root_pairs;
    }

    // Validate the entire setting even if an earlier pair matched.
    int matched = 0;
    for (;;) {
        const char *end = strchr(pair, ';');
        if (!end) {
            end = pair + strlen(pair);
        }
        const char *separator = memchr(pair, '=', (size_t)(end - pair));
        if (!separator) {
            return INVALID_ROOT_PAIRS;
        }
        const char *target = separator + 1;
        size_t source_length = (size_t)(separator - pair);
        size_t target_length = (size_t)(end - target);
        if (memchr(target, '=', target_length) || !clean_absolute_path(pair, source_length) ||
            !clean_absolute_path(target, target_length)) {
            return INVALID_ROOT_PAIRS;
        }
        matched |= resolved && below_root(input, pair, source_length) &&
                   below_root(resolved, target, target_length);
        if (*end == '\0') {
            return matched ? MATCHED_PATH : UNMATCHED_PATH;
        }
        pair = end + 1;
    }
}

static int skip_media(const char *reason)
{
    const char *debug = getenv("PSF_DEBUG");
    if (debug && strcmp(debug, "1") == 0) {
        dprintf(STDERR_FILENO, "plex-subtitle-filter skip=%s\n", reason);
    }
    return 0;
}

static unsigned int first_subtitle(const AVFormatContext *context)
{
    for (unsigned int slot = 0; slot < context->nb_streams; slot++) {
        if (context->streams[slot]->codecpar->codec_type == AVMEDIA_TYPE_SUBTITLE) {
            return slot;
        }
    }
    return context->nb_streams;
}

static int eligible_media(const AVFormatContext *context, unsigned int *first)
{
    const char *input = context->url;
    int valid_path = input && clean_absolute_path(input, strlen(input));
    const char *format = context->iformat ? context->iformat->name : NULL;
    int matroska = format && strcmp(format, "matroska,webm") == 0;
    int mp4 = format && strcmp(format, "mov,mp4,m4a,3gp,3g2,mj2") == 0;

    // Avoid media lookups unless discovery found a track we might hide.
    *first = valid_path && (matroska || mp4) ? first_subtitle(context) : context->nb_streams;
    char path[PATH_MAX];
    const char *resolved = *first < context->nb_streams ? realpath(input, path) : NULL;

    // Validate the setting even when this particular file cannot be resolved.
    enum root_match match = match_root_pair(input, resolved);
    if (match == INVALID_ROOT_PAIRS) {
        static atomic_flag warned = ATOMIC_FLAG_INIT;
        if (!atomic_flag_test_and_set(&warned)) {
            dprintf(STDERR_FILENO, "plex-subtitle-filter warning=invalid_root_pairs\n");
        }
        return 0;
    }
    if (!valid_path) {
        return skip_media("invalid_path");
    }
    if (!matroska && !mp4) {
        return skip_media("unsupported_format");
    }
    if (*first == context->nb_streams) {
        return skip_media("no_subtitles");
    }
    if (!resolved) {
        return skip_media("unresolved_path");
    }
    if (match != MATCHED_PATH) {
        return skip_media("unmatched_path");
    }

    const char *extension = strrchr(resolved, '.');
    if (!extension || (strcasecmp(extension, ".mkv") != 0 &&
                       strcasecmp(extension, matroska ? ".webm" : ".mp4") != 0)) {
        return skip_media("unsupported_format");
    }

    struct stat status;
    if (stat(resolved, &status) != 0) {
        return skip_media("unresolved_path");
    }
    if (!S_ISREG(status.st_mode)) {
        return skip_media("not_regular_file");
    }
    return 1;
}

int avformat_find_stream_info(AVFormatContext *context, AVDictionary **options)
{
    int (*discover)(AVFormatContext *, AVDictionary **) =
        dlsym(RTLD_NEXT, "avformat_find_stream_info");
    if (!discover) {
        return AVERROR(ENOSYS);
    }

    int result = discover(context, options);
    unsigned int first;
    if (result < 0 || !scanner_analysis() || !eligible_media(context, &first)) {
        return result;
    }

    unsigned int hidden = 0;
    for (unsigned int slot = first; slot < context->nb_streams; slot++) {
        AVCodecParameters *parameters = context->streams[slot]->codecpar;
        if (parameters->codec_type == AVMEDIA_TYPE_SUBTITLE) {
            // Preserve absolute stream indices and every field except the media type.
            parameters->codec_type = AVMEDIA_TYPE_DATA;
            hidden++;
        }
    }
    dprintf(STDERR_FILENO, "plex-subtitle-filter embedded_subtitles_hidden=%u\n", hidden);
    return result;
}
