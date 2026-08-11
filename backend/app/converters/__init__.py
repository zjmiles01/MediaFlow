from app.converters import archives, documents, images, media, office
from app.converters.base import ConversionContext, Converter
from app.media.registry import Engine

CONVERTERS: dict[Engine, Converter] = {
    Engine.FFMPEG: media.convert,
    Engine.IMAGE: images.convert,
    Engine.OFFICE: office.convert,
    Engine.DOCUMENT: documents.convert,
    Engine.ARCHIVE: archives.convert,
}


def get_converter(engine: Engine) -> Converter:
    return CONVERTERS[engine]


__all__ = ["CONVERTERS", "ConversionContext", "Converter", "get_converter"]
