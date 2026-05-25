export const mockStatus = {
  status: "idle",
  progress: 0,
  scanned: 0,
  identified: 0,
  skipped: 0
};

export const mockLedger = [
  {
    file_name: "GF1_scene_01.tif",
    file_path: "F:/RemoteSensingData/GF1_scene_01.tif",
    file_size_mb: 298.12,
    band_count: 4,
    resolution_x: 2,
    resolution_y: 2,
    extent_min_x: 108.21,
    extent_min_y: 33.98,
    extent_max_x: 108.92,
    extent_max_y: 34.46,
    image_category: "Multispectral",
    product_level: "Original",
    status: "OK"
  },
  {
    file_name: "Sentinel1_sar_A.img",
    file_path: "F:/RemoteSensingData/Sentinel1_sar_A.img",
    file_size_mb: 510.55,
    band_count: 2,
    resolution_x: 10,
    resolution_y: 10,
    extent_min_x: 109.01,
    extent_min_y: 34.01,
    extent_max_x: 110.12,
    extent_max_y: 34.9,
    image_category: "SAR",
    product_level: "Original",
    status: "OK"
  },
  {
    file_name: "merged_mosaic.tif",
    file_path: "F:/RemoteSensingData/output/merged_mosaic.tif",
    file_size_mb: 1024.44,
    band_count: 3,
    resolution_x: 1,
    resolution_y: 1,
    extent_min_x: 107.5,
    extent_min_y: 33.5,
    extent_max_x: 110.5,
    extent_max_y: 35.2,
    image_category: "Optical",
    product_level: "MosaicOrFusion",
    status: "OK"
  },
  {
    file_name: "broken_file.jp2",
    file_path: "F:/RemoteSensingData/broken_file.jp2",
    file_size_mb: 40.09,
    band_count: 0,
    resolution_x: 0,
    resolution_y: 0,
    extent_min_x: 0,
    extent_min_y: 0,
    extent_max_x: 0,
    extent_max_y: 0,
    image_category: "Unknown",
    product_level: "Unknown",
    status: "SKIPPED",
    message: "Cannot open with GDAL (maybe corrupted or unsupported)"
  }
];
