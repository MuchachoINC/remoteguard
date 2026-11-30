local DataStoreService = game:GetService("DataStoreService")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local SaveScore = ReplicatedStorage.Remotes.SaveScore
local store = DataStoreService:GetDataStore("Scores")
local lastUsed = {}

SaveScore.OnServerEvent:Connect(function(player, score)
	assert(typeof(score) == "number")
	if lastUsed[player] and os.clock() - lastUsed[player] < 5 then
		return
	end
	lastUsed[player] = os.clock()
	local key = "Player_" .. player.UserId
	store:SetAsync(key, score)
end)
