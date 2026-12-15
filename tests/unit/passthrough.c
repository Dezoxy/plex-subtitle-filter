#include <libavformat/avformat.h>

int (*test_discovery)(AVFormatContext *, AVDictionary **);

int avformat_find_stream_info(AVFormatContext *context, AVDictionary **options)
{
    return test_discovery(context, options);
}
